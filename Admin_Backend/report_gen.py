import os
import json
from datetime import datetime
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from sqlalchemy.orm import Session
from sqlalchemy import desc

import models

def generate_agent_report(agent_id: str, db: Session) -> str:
    """Generates a PDF report for a specific agent and returns the file path."""
    
    # 1. Fetch Agent and Logs from the DB
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise ValueError("Agent not found")

    logs = db.query(models.Log).filter(
        models.Log.agent_id == agent_id
    ).order_by(desc(models.Log.timestamp)).limit(100).all() # Grab the last 100 logs to keep it clean

    # 2. Setup the Document
    os.makedirs("uploads/reports", exist_ok=True)
    file_path = f"uploads/reports/Report_{agent.hostname}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    
    doc = SimpleDocTemplate(file_path, pagesize=letter)
    styles = getSampleStyleSheet()
    elements = []

    # 3. Add Title & Header
    elements.append(Paragraph(f"Security & Activity Report: {agent.hostname}", styles['Title']))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph(f"<b>Agent ID:</b> {agent.id}", styles['Normal']))
    elements.append(Paragraph(f"<b>IP Address:</b> {agent.ip_address}", styles['Normal']))
    elements.append(Paragraph(f"<b>Report Generated:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", styles['Normal']))
    elements.append(Spacer(1, 20))

    # 4. Build the Activity Table Data
    table_data = [["Timestamp", "Event Type", "Event Details"]] # Header row
    
    for log in logs:
        time_str = log.timestamp.strftime("%Y-%m-%d %H:%M:%S") if log.timestamp else "N/A"
        
        # Clean up the JSON string so it looks nice in the PDF
        try:
            details_dict = json.loads(log.event_data)
            # Just grab the most important parts for the table
            if "app" in details_dict:
                details_str = f"App: {details_dict['app']} | {details_dict.get('title', '')}"
            elif "name" in details_dict and "pid" in details_dict:
                details_str = f"Process: {details_dict['name']} (PID: {details_dict['pid']})"
            else:
                details_str = str(details_dict)[:60] + "..." # Truncate if too long
        except json.JSONDecodeError:
            details_str = str(log.event_data)[:60]

        table_data.append([time_str, str(log.event_type.value), details_str])

    # 5. Draw the Table
    if len(table_data) > 1:
        t = Table(table_data, colWidths=[120, 100, 300])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.darkblue), # Header background
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), # Header text
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige), # Alternating row color base
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        elements.append(t)
    else:
        elements.append(Paragraph("No activity logs found for this agent.", styles['Normal']))

    # 6. Build the PDF and save it to the disk
    doc.build(elements)
    
    return file_path