from io import BytesIO
from typing import Optional
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image as PILImage


HEATMAP_MAX_WIDTH = 420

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


SUMMARY_TABLE_STYLE = TableStyle([
    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e293b')),
    ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
    ('ALIGN', (0,0), (-1,-1), 'CENTER'),
    ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
    ('BOTTOMPADDING', (0,0), (-1,0), 12),
    ('BACKGROUND', (0,1), (-1,-1), colors.HexColor('#f1f5f9')),
    ('GRID', (0,0), (-1,-1), 1, colors.HexColor('#cbd5e1')),
])

CORR_TABLE_STYLE = TableStyle([
    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#334155')),
    ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
    ('ALIGN', (0,0), (-1,-1), 'CENTER'),
    ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
])

COL_TABLE_STYLE = TableStyle([
    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#e2e8f0')),
    ('ALIGN', (0,0), (-1,-1), 'LEFT'),
    ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
    ('BOTTOMPADDING', (0,0), (-1,0), 6),
    ('GRID', (0,0), (-1,-1), 0.25, colors.HexColor('#e2e8f0')),
])


def create_pdf_report(report_data: dict) -> BytesIO:
    """Generates a formatted PDF from the report data."""
    buffer = BytesIO()
    
    doc = SimpleDocTemplate(
        buffer, 
        pagesize=letter,
        rightMargin=40, leftMargin=40,
        topMargin=40, bottomMargin=40
    )
    
    styles = getSampleStyleSheet()
    title_style = styles['Heading1']
    title_style.alignment = 1
    heading_style = styles['Heading2']
    normal_style = styles['Normal']
    
    story = []
    
    # --- HEADER ---
    story.append(Paragraph(f"Analysis Report: {escape(report_data.get('filename', 'Dataset'))}", title_style))
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"<b>Report ID:</b> {report_data.get('report_id')}", normal_style))
    story.append(Spacer(1, 24))
    
    # --- GENERAL OVERVIEW (Table) ---
    story.append(Paragraph("General Overview", heading_style))
    story.append(Spacer(1, 12))
    
    summary_data = [
        ["Total Rows", "Total Columns", "Missing Values", "Duplicate Rows"],
        [
            str(report_data.get('total_rows')), 
            str(report_data.get('total_columns')), 
            str(report_data.get('total_missing_values')), 
            f"{report_data.get('duplicate_rows')} ({report_data.get('duplicate_rows_pct')}%)"
        ]
    ]
    
    summary_table = Table(summary_data, colWidths=[130, 130, 130, 130])
    summary_table.setStyle(SUMMARY_TABLE_STYLE)
    story.append(summary_table)
    story.append(Spacer(1, 24))
    
    # --- DATA QUALITY ALERTS ---
    story.append(Paragraph("Data Quality Alerts", heading_style))
    story.append(Spacer(1, 12))
    
    alerts = []
    if misses := report_data.get('high_missing_columns'):
        alerts.append(f"<b>High Missingness:</b> {escape(', '.join(misses))}")
    if constants := report_data.get('constant_columns'):
        alerts.append(f"<b>Constant Columns:</b> {escape(', '.join(constants))}")
    if ids := report_data.get('id_columns'):
        alerts.append(f"<b>IDs:</b> {escape(', '.join(ids))}")
        
    if not alerts:
        story.append(Paragraph("No critical alerts detected in the dataset.", normal_style))
    else:
        for alert in alerts:
            story.append(Paragraph(alert, normal_style))
            story.append(Spacer(1, 6))
            
    story.append(Spacer(1, 24))
    
    # --- STRONG CORRELATIONS ---
    correlations = report_data.get('correlations', [])
    if correlations:
        # Helvetica has no Greek letters or arrows, so they are spelled out in the PDF
        story.append(Paragraph(f"Strong Correlations (|r| or |rho| >= {report_data.get('correlation_threshold')})", heading_style))
        story.append(Spacer(1, 12))
        
        corr_data = [["Variable 1", "Variable 2", "Pearson (r)", "Spearman (rho)"]]
        for item in correlations:
            values = [item.get('value'), item.get('spearman')]
            corr_data.append([item['col1'], item['col2'], *("-" if v is None else str(v) for v in values)])

        corr_table = Table(corr_data, colWidths=[160, 160, 90, 90])
        corr_table.setStyle(CORR_TABLE_STYLE)
        story.append(corr_table)
        story.append(Spacer(1, 24))

    # --- CATEGORICAL ASSOCIATIONS ---
    associations = report_data.get('associations', [])
    if associations:
        threshold = report_data.get('association_threshold')
        story.append(Paragraph(f"Categorical Associations (V or eta >= {threshold})", heading_style))
        story.append(Spacer(1, 12))
        assoc_data = [["Variable 1", "Variable 2", "Measure", "Value"]]
        for item in associations:
            is_eta = item['measure'] == 'eta'
            assoc_data.append([item['col1'], ("-> " if is_eta else "") + item['col2'],
                               "Correlation ratio (eta)" if is_eta else "Cramér's V", str(item['value'])])
        assoc_table = Table(assoc_data, colWidths=[140, 140, 150, 70])
        assoc_table.setStyle(CORR_TABLE_STYLE)
        story.append(assoc_table)
        story.append(Spacer(1, 24))

    # --- CORRELATION MATRICES ---
    for title, matrix_key in [("Pearson Correlation Matrix", 'correlation_matrix'),
                              ("Spearman Correlation Matrix", 'spearman_matrix')]:
        heatmap = correlation_heatmap(report_data.get(matrix_key, {}))
        if not heatmap:
            continue
        width_px, height_px = ImageReader(heatmap).getSize()
        heatmap.seek(0)
        width = min(HEATMAP_MAX_WIDTH, width_px / 2.5)
        # Keeps the heading on the same page as its image
        story.append(KeepTogether([
            Paragraph(title, heading_style),
            Spacer(1, 12),
            Image(heatmap, width=width, height=width * height_px / width_px),
        ]))
        story.append(Spacer(1, 24))

    # --- COLUMN DETAILS ---
    story.append(Paragraph("Column Details", heading_style))
    story.append(Spacer(1, 12))
    
    for col_name, stats in report_data.get('columns', {}).items():
        col_type = stats.get('type')
        
        if col_type == 'Identifier' or stats.get('is_suggested_id'):
            continue 

        # Paragraph text is markup, so names must be escaped
        col_header = f"<b>{escape(col_name)}</b> <font color='#64748b'>({col_type or 'Unknown'})</font>"
        story.append(Paragraph(col_header, styles['Heading3']))
        
        stat_data = [
            ["Metric", "Value"],
            ["Missing", f"{stats.get('missing')} ({stats.get('missing_pct')}%)"],
            ["Unique Values", str(stats.get('unique_values'))]
        ]
        
        if col_type == 'Numeric':
            stat_data.extend([
                ["Mean", str(stats.get('mean'))],
                ["Median", str(stats.get('median'))],
                ["Min / Max", f"{stats.get('min')} / {stats.get('max')}"],
                ["Outliers", str(stats.get('outliers'))],
                ["Zero Count", str(stats.get('zero_count'))],
            ])
        elif col_type == 'Date':
            stat_data.extend([
                ["Earliest", str(stats.get('earliest'))],
                ["Latest", str(stats.get('latest'))],
                ["Date Span", f"{stats.get('date_span_days')} days"],
            ])
        elif col_type == 'Boolean':
            stat_data.extend([
                ["True Count", str(stats.get('true_count'))],
                ["False Count", str(stats.get('false_count'))],
            ])
        elif col_type == 'Categorical':
            stat_data.extend([
                ["Most Frequent", str(stats.get('most_frequent'))],
                ["Entropy", str(stats.get('entropy'))],
            ])
            
        col_table = Table(stat_data, colWidths=[200, 300])
        col_table.setStyle(COL_TABLE_STYLE)
        
        story.append(col_table)
        story.append(Spacer(1, 18))

    doc.build(story)
    
    buffer.seek(0)
    return buffer