"""Does a denial pull up the right policy? Needs a built index (python run_ingest.py).

    python scripts/eval_retrieval.py

40 hand-written denials, each labeled with the one policy PDF that covers it. A
hit means that PDF is among the top 3 passages, which is what an appeal letter
gets to quote. Compares plain vector search on the denial text with the
retriever the app uses.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GROQ_API_KEY", "benchmark")
os.environ.setdefault("LOG_LEVEL", "ERROR")

from app.rag.embedder import get_embedding  # noqa: E402
from app.rag.retriever import _retrieve_policy, _search, clean_source_label  # noqa: E402

TOP_K = 3

# (payer as printed on the letter, CPT, denial reason, start of the right PDF's name)
CASES = [
    ("UnitedHealthcare", "29881", "Knee arthroscopy with meniscectomy not medically necessary", "uhc_knee"),
    ("UnitedHealthcare", "27447", "Total knee replacement denied, conservative treatment not documented", "uhc_knee"),
    ("UnitedHealthcare", "27412", "Cartilage implantation in the knee is not covered", "uhc_knee"),
    ("Blue Cross Blue Shield of Texas", "29881", "Arthroscopic surgery for knee osteoarthritis is not medically necessary", "bcbs_ortho"),
    ("Blue Cross Blue Shield of Texas", "29880", "No supervised physical therapy before meniscus surgery", "bcbs_ortho"),
    ("Aetna", "73721", "MRI of the knee not medically necessary", "aetna_msk"),
    ("Aetna", "73221", "MRI of the shoulder joint denied, no prior conservative care", "aetna_msk"),
    ("Aetna", "72148", "Lumbar spine MRI denied for low back pain", "MSK_Imaging"),
    ("Aetna", "72141", "MRI of the cervical spine is not medically necessary", "MSK_Imaging"),
    ("Aetna", "20610", "Hyaluronic acid knee injections are not covered", "aetna_medical"),
    ("Aetna", "20611", "Viscosupplementation repeated less than 6 months after last series", "aetna_medical"),
    ("Community Health Plan of Washington", "29881", "Knee arthroscopy does not meet criteria", "Knee_Arthroscopy"),
    ("Community Health Plan of Washington", "27447", "Knee arthroplasty denied for missing documentation", "Knee_Arthroscopy"),
    ("Centene", "27415", "Osteochondral allograft of the knee is investigational", "ArticularCartilage"),
    ("Health Net", "27412", "Autologous chondrocyte implantation criteria not met", "ArticularCartilage"),
    ("Arkansas Blue Cross and Blue Shield", "29868", "Meniscal allograft transplantation not covered", "Coverage Policy Manual"),
    ("Arkansas Blue Cross and Blue Shield", "", "Collagen meniscus implant is investigational", "Coverage Policy Manual"),
    ("Excellus BlueCross BlueShield", "27412", "Autologous chondrocyte implantation not medically necessary", "EXC-PRV"),
    ("Excellus BlueCross BlueShield", "27412", "MACI implant denied because of osteoarthritis in the knee", "EXC-PRV"),
    ("Cigna", "97014", "Electrical stimulation therapy in the clinic is unproven", "cpg272"),
    ("Cigna", "", "Pelvic floor electrical stimulation is not medically necessary", "cpg272"),
    ("Cigna", "73221", "MRI of the upper extremity joint does not meet imaging guidelines", "Musculoskeletal_Imaging"),
    ("Cigna", "73718", "Foot MRI for suspected stress fracture denied, no x-ray first", "Musculoskeletal_Imaging"),
    ("Cigna", "", "Hospital-based imaging department is not a medically necessary site of care", "cigna_cardiac"),
    ("Cigna", "", "High-tech radiology should be done at a free-standing facility", "cigna_cardiac"),
    ("Medicare", "29877", "Arthroscopic lavage and debridement for the osteoarthritic knee is not covered", "medicare_lcd"),
    ("Medicare", "29881", "Knee arthroscopy not reasonable and necessary", "medicare_lcd"),
    ("Humana", "62323", "Lumbar epidural steroid injection exceeds the limit", "Injections"),
    ("Humana", "20552", "Trigger point injections are not medically necessary", "Injections"),
    ("Humana", "27096", "Sacroiliac joint injection denied", "Injections"),
    ("Molina Healthcare", "28296", "Bunion surgery is cosmetic and not medically necessary", "MCP-700"),
    ("Molina Healthcare", "28297", "Bunionectomy denied, hallux valgus angle not documented", "MCP-700"),
    ("Molina Healthcare", "", "Service does not meet the definition of medically necessary services", "Medically_Necessary"),
    ("Molina Healthcare", "", "No prior authorization request was submitted before the service in Wisconsin", "prior_auth"),
    ("Kaiser Permanente", "72141", "Cervical spine MRI denied, under 6 weeks of conservative treatment", "mri_cspine"),
    ("Kaiser Permanente", "22612", "Lumbar spinal fusion criteria not met", "lumbar-spinal"),
    ("Kaiser Permanente", "22633", "Fusion surgery for spondylolisthesis not medically necessary", "lumbar-spinal"),
    ("Carelon", "22551", "Anterior cervical discectomy and fusion not appropriate", "MSK-Spine"),
    ("Carelon", "63030", "Lumbar discectomy denied, conservative management not completed", "MSK-Spine"),
    ("Florida Medicaid", "", "Early intervention services for an infant are not covered", "59G"),
]


def plain_search(payer, cpt, reason):
    hits = _search(get_embedding(f"{payer} denied CPT {cpt}. {reason}"), TOP_K)
    return [clean_source_label(meta["source"]) for _, meta in hits]


def app_search(payer, cpt, reason):
    return [hit["source"] for hit in _retrieve_policy(payer, "", TOP_K, None, cpt, reason)]


def main():
    for name, search in (("plain vector search", plain_search), ("CLAIRO retriever", app_search)):
        misses = []
        first = 0
        for payer, cpt, reason, right in CASES:
            sources = search(payer, cpt, reason)
            label = clean_source_label(right)
            first += sources[0].startswith(label)
            if not any(s.startswith(label) for s in sources):
                misses.append(f"    missed: {payer}, {reason} -> {sources}")
        hits = len(CASES) - len(misses)
        print(f"{name}: right policy in the top {TOP_K} for {hits} of {len(CASES)} "
              f"({hits / len(CASES):.0%}), first for {first}")
        print("\n".join(misses))


if __name__ == "__main__":
    main()
