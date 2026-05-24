import os
import json
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy import desc
from fpdf import FPDF

import models
from enums import LogEventType

class PDF(FPDF):
    def __init__(self, hostname, ip_address):
        super().__init__(orientation='P', unit='mm', format='A4')
        self.hostname = hostname
        self.ip_address = ip_address
        self.set_margins(20, 20, 20)
        self.set_auto_page_break(auto=False) # Manual pagination for strict layout control

    def header(self):
        self.set_y(20)
        
        # Bold right-aligned title with date
        self.set_font("helvetica", "B", 14)
        self.set_text_color(50, 50, 50)
        self.cell(0, 5, f"OmniGuard Security Report - {datetime.now().strftime('%Y-%m-%d')}", align="R", new_x="LMARGIN", new_y="NEXT")
        
        self.set_font("helvetica", "I", 10)
        self.set_text_color(100, 100, 100)
        self.cell(0, 5, f"Target: {self.hostname} ({self.ip_address})", align="R", new_x="LMARGIN", new_y="NEXT")
        
        # Decorative horizontal line
        self.set_draw_color(100, 100, 100)
        self.set_line_width(0.5)
        self.line(20, 35, 190, 35)
        
        self.set_y(40) # Safe starting point below header

    def footer(self):
        # Decorative horizontal line
        self.set_draw_color(100, 100, 100)
        self.set_line_width(0.5)
        self.line(20, 275, 190, 275)
        
        self.set_y(-25) # Extra safe zone padding above the bottom of the page
        self.set_font("helvetica", "I", 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")

def generate_agent_report(agent_id: str, db: Session) -> str:
    """Generates a PDF report using FPDF for a specific agent and returns the file path."""
    
    # 1. Fetch Agent
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise ValueError("Agent not found")

    # 2. Setup the Document
    os.makedirs("uploads/reports", exist_ok=True)
    file_path = f"uploads/reports/Report_{agent.hostname}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    
    pdf = PDF(hostname=agent.hostname, ip_address=agent.ip_address)
    pdf.add_page()

    # 3. Fetch Metrics for Executive Summary
    raw_flagged_logs = db.query(models.Log).filter(
        models.Log.agent_id == agent_id,
        models.Log.event_type == LogEventType.FLAGGED_PROCESS
    ).all()

    seen_pids = set()
    total_flagged = 0
    for log in raw_flagged_logs:
        try:
            data = json.loads(log.event_data)
            pid = data.get('pid')
            if pid:
                if pid not in seen_pids:
                    seen_pids.add(pid)
                    total_flagged += 1
            else:
                total_flagged += 1
        except:
            total_flagged += 1

    total_errors = db.query(models.Log).filter(
        models.Log.agent_id == agent_id,
        models.Log.event_type == LogEventType.SYSTEM_ERROR
    ).count()
    
    total_events = db.query(models.Log).filter(models.Log.agent_id == agent_id).count()

    # 4. Print Executive Summary
    pdf.set_font("helvetica", "B", 14)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 10, "Executive Summary", new_x="LMARGIN", new_y="NEXT")
    
    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 8, f"Report Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 8, f"Total Events Logged: {total_events}", new_x="LMARGIN", new_y="NEXT")
    
    pdf.set_text_color(200, 50, 50)
    pdf.cell(0, 8, f"Total Flagged Processes: {total_flagged}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 8, f"Total System Errors: {total_errors}", new_x="LMARGIN", new_y="NEXT")
    
    pdf.ln(10)
    
    # 5. Fetch Activity Logs
    logs = db.query(models.Log).filter(
        models.Log.agent_id == agent_id
    ).order_by(desc(models.Log.timestamp)).limit(150).all()

    pdf.set_font("helvetica", "B", 14)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 10, "Recent Telemetry Logs", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Table Header
    pdf.set_fill_color(240, 240, 240)
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("helvetica", "B", 10)
    
    col_widths = [40, 30, 100]
    
    pdf.cell(col_widths[0], 8, "Timestamp", border=1, fill=True, align="C")
    pdf.cell(col_widths[1], 8, "Event Type", border=1, fill=True, align="C")
    pdf.cell(col_widths[2], 8, "Details", border=1, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")

    # Table Body
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("helvetica", "", 9)
    
    for log in logs:
        # Prevent cut-offs by explicitly creating a new page if we are near the bottom
        if pdf.get_y() > 250:
            pdf.add_page()
            
            # Print table header again on new page
            pdf.set_fill_color(240, 240, 240)
            pdf.set_text_color(0, 0, 0)
            pdf.set_font("helvetica", "B", 10)
            pdf.cell(col_widths[0], 8, "Timestamp", border=1, fill=True, align="C")
            pdf.cell(col_widths[1], 8, "Event Type", border=1, fill=True, align="C")
            pdf.cell(col_widths[2], 8, "Details", border=1, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(0, 0, 0)
            pdf.set_font("helvetica", "", 9)

        time_str = log.timestamp.strftime("%Y-%m-%d %H:%M:%S") if log.timestamp else "N/A"
        event_type = str(log.event_type.value)
        
        try:
            details_dict = json.loads(log.event_data)
            if "app" in details_dict:
                details_str = f"App: {details_dict['app']} | {details_dict.get('title', '')}"
            elif "name" in details_dict and "pid" in details_dict:
                details_str = f"Process: {details_dict['name']} (PID: {details_dict['pid']})"
            else:
                details_str = str(details_dict)[:150]
        except json.JSONDecodeError:
            details_str = str(log.event_data)[:150]

        # Multi-cell for the Details column
        # Save X and Y before printing the row
        x_start = pdf.get_x()
        y_start = pdf.get_y()
        
        # Calculate the number of lines the details_str will take
        lines = pdf.multi_cell(col_widths[2], 6, details_str, border=0, split_only=True)
        row_height = 6 * len(lines)
        if row_height < 10:
            row_height = 10 # Minimum row height
            
        # Check again if this specific row will break the page
        if y_start + row_height > 250:
            pdf.add_page()
            pdf.set_y(40) # Reset Y to start below the header on new page
            
            # Re-print table header
            pdf.set_fill_color(240, 240, 240)
            pdf.set_font("helvetica", "B", 10)
            pdf.cell(col_widths[0], 10, "Timestamp", border=1, fill=True, align="C")
            pdf.cell(col_widths[1], 10, "Event Type", border=1, fill=True, align="C")
            pdf.cell(col_widths[2], 10, "Details", border=1, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("helvetica", "", 9)
            x_start = pdf.get_x()
            y_start = pdf.get_y()

        # Print Time
        pdf.set_xy(x_start, y_start)
        pdf.cell(col_widths[0], row_height, time_str, border=1, align="C")
        
        # Print Event Type
        pdf.set_xy(x_start + col_widths[0], y_start)
        pdf.cell(col_widths[1], row_height, event_type, border=1, align="C")
        
        # Print Details (Draw empty cell for border, then text)
        pdf.set_xy(x_start + col_widths[0] + col_widths[1], y_start)
        pdf.cell(col_widths[2], row_height, "", border=1) # The border
        
        pdf.set_xy(x_start + col_widths[0] + col_widths[1] + 2, y_start + (row_height - (6 * len(lines))) / 2)
        pdf.multi_cell(col_widths[2] - 4, 6, details_str, border=0, align="L")
        
        # Move Y down for the next row
        pdf.set_y(y_start + row_height)

    # 6. Save the PDF
    pdf.output(file_path)
    
    return file_path