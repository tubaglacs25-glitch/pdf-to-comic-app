"""Builds the sample PDFs used for manual testing.

Run from backend/:  .venv/bin/python -m scripts.make_samples
"""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.pdf_factory import make_locked_pdf, make_scanned_pdf, make_text_pdf  # noqa: E402

SAMPLES_DIR = BACKEND_DIR / "samples"

PHOTOSYNTHESIS_PAGES = [
    """Photosynthesis: Study Notes

Photosynthesis is the process by which green plants, algae and some bacteria turn light energy into chemical energy stored in glucose. It takes place mainly in the leaves, inside small structures called chloroplasts.

The overall equation is often written as: 6CO2 + 6H2O + light energy -> C6H12O6 + 6O2. Carbon dioxide and water are the raw materials, and oxygen is released as a by-product.

Chlorophyll is the green pigment that absorbs light energy and transfers it to the reaction centre. It absorbs red and blue light most strongly and reflects green light, which is why leaves look green.

A leaf is built for photosynthesis: its broad flat blade captures light, and tiny pores called stomata let carbon dioxide diffuse in while water vapour and oxygen diffuse out.""",
    """The Light Reactions

The light reactions take place in the thylakoid membranes of the chloroplast. Light strikes photosystems II and I, and the absorbed energy excites electrons to a higher energy level.

Water is split at photosystem II, releasing electrons, protons and oxygen. This step is called photolysis and it is the source of the oxygen we breathe.

As electrons pass along the electron transport chain, protons are pumped into the thylakoid space. The resulting proton gradient drives ATP synthase, which produces ATP.

Electrons ultimately reduce NADP+ to NADPH. Both ATP and NADPH are then released into the stroma to power the Calvin cycle.""",
    """The Calvin Cycle

The Calvin cycle takes place in the stroma and does not need light directly, which is why it was once called the dark reactions. It uses the ATP and NADPH made in the light reactions.

Carbon fixation begins when the enzyme RuBisCO attaches carbon dioxide to a five-carbon sugar called RuBP. The unstable six-carbon product immediately splits into two molecules of three-phosphoglycerate.

Using ATP and NADPH, these molecules are reduced to glyceraldehyde-3-phosphate, or G3P. Most of the G3P is recycled to regenerate RuBP, and a small amount is used to build glucose.

The rate of photosynthesis is limited by light intensity, carbon dioxide concentration and temperature. Farmers can raise yields in greenhouses by enriching the air with carbon dioxide.""",
]


def main() -> None:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    (SAMPLES_DIR / "photosynthesis-notes.pdf").write_bytes(
        make_text_pdf(PHOTOSYNTHESIS_PAGES, title="Photosynthesis - Study Notes")
    )
    (SAMPLES_DIR / "scanned-handout.pdf").write_bytes(
        make_scanned_pdf(PHOTOSYNTHESIS_PAGES[:2])
    )
    long_pages = [
        f"Chapter {number}\n\nThis is page {number} of a long report. "
        + "It has plenty of readable text so the scanned check passes. " * 6
        for number in range(1, 22)
    ]
    (SAMPLES_DIR / "long-report-21-pages.pdf").write_bytes(
        make_text_pdf(long_pages, title="Long report")
    )
    (SAMPLES_DIR / "locked.pdf").write_bytes(
        make_locked_pdf(PHOTOSYNTHESIS_PAGES[:1])
    )

    for path in sorted(SAMPLES_DIR.glob("*.pdf")):
        size_kb = path.stat().st_size / 1024
        print(f"wrote {path.relative_to(BACKEND_DIR)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
