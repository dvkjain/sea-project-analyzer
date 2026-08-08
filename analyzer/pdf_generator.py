from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

# Pre-define static table styles to save memory during PDF generation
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
    
    # Document Setup
    doc = SimpleDocTemplate(
        buffer, 
        pagesize=letter,
        rightMargin=40, leftMargin=40,
        topMargin=40, bottomMargin=40
    )
    
    # Text Styles
    styles = getSampleStyleSheet()
    title_style = styles['Heading1']
    title_style.alignment = 1  # Centered
    heading_style = styles['Heading2']
    normal_style = styles['Normal']
    
    # List of elements that will make up the PDF
    story = []
    
    # --- HEADER ---
    story.append(Paragraph(f"Analysis Report: {report_data.get('filename', 'Dataset')}", title_style))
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
    # Using walrus operator (:=) to assign and check in one line
    if misses := report_data.get('high_missing_columns'):
        alerts.append(f"<b>High Missingness:</b> {', '.join(misses)}")
    if constants := report_data.get('constant_columns'):
        alerts.append(f"<b>Constant Columns:</b> {', '.join(constants)}")
    if ids := report_data.get('id_columns'):
        alerts.append(f"<b>IDs:</b> {', '.join(ids)}")
        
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
        story.append(Paragraph(f"Strong Correlations (|r| >= {report_data.get('correlation_threshold')})", heading_style))
        story.append(Spacer(1, 12))
        
        corr_data = [["Variable 1", "Variable 2", "Pearson (r)"]]
        for item in correlations:
            corr_data.append([item['col1'], item['col2'], str(item['value'])])
            
        corr_table = Table(corr_data, colWidths=[200, 200, 100])
        corr_table.setStyle(CORR_TABLE_STYLE)
        story.append(corr_table)
        story.append(Spacer(1, 24))

    # --- COLUMN DETAILS ---
    story.append(Paragraph("Column Details", heading_style))
    story.append(Spacer(1, 12))
    
    for col_name, stats in report_data.get('columns', {}).items():
        col_type = stats.get('type')
        
        # Skip identifier columns in the detailed PDF rendering
        if col_type == 'Identifier' or stats.get('is_suggested_id'):
            continue 

        col_header = f"<b>{col_name}</b> <font color='#64748b'>({col_type or 'Unknown'})</font>"
        story.append(Paragraph(col_header, styles['Heading3']))
        
        # Build statistics table based on type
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

    # Build the PDF
    doc.build(story)
    
    # Reset buffer cursor to the beginning
    buffer.seek(0)
    return buffer