from io import BytesIO
from typing import Optional

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image as PILImage

MAX_LABEL_LENGTH = 20
MAX_ANNOTATED_COLUMNS = 12   # above this, the numbers no longer fit in the cells


def _short(name: str) -> str:
    return name if len(name) <= MAX_LABEL_LENGTH else name[:MAX_LABEL_LENGTH - 1] + "…"


def correlation_heatmap(matrix: dict) -> Optional[BytesIO]:
    """PNG of the Pearson correlation matrix, or None with fewer than two columns."""
    columns, values = matrix.get("columns", []), matrix.get("matrix", [])
    if len(columns) < 2:
        return None

    size = min(7, 2.5 + 0.45 * len(columns))
    fig = Figure(figsize=(size, size), dpi=150)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()

    # RdBu_r: +1 red, -1 blue, like the web page's heatmap
    image = ax.imshow(values, cmap="RdBu_r", vmin=-1, vmax=1)
    labels = [_short(str(c)) for c in columns]
    ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right", fontsize=7)
    ax.set_yticks(range(len(labels)), labels, fontsize=7)
    fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04).ax.tick_params(labelsize=7)

    if len(columns) <= MAX_ANNOTATED_COLUMNS:
        for i, row in enumerate(values):
            for j, value in enumerate(row):
                ax.text(j, i, f"{value:.2f}", ha="center", va="center", fontsize=6,
                        color="white" if abs(value) > 0.6 else "black")

    fig.tight_layout()

    rgba = BytesIO()
    fig.savefig(rgba, format="png")
    rgb = BytesIO()
    PILImage.open(rgba).convert("RGB").save(rgb, format="png")
    rgb.seek(0)
    return rgb
