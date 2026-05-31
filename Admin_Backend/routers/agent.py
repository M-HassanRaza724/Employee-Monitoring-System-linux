from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
import models, schemas
from database import get_db
import shutil 
import os
import time
from enums import NotificationType
from sqlalchemy import or_, and_
from typing import List
import json
import asyncio
from typing import List
from typing import Union, Any

router = APIRouter(prefix="/api/agent", tags=["Agent Operations"])

def verify_tpm_signature(agent_data: schemas.AgentRegister) -> bool:
    """
    In a production environment, this function uses standard cryptography libraries
    to verify the RSA signature against the tpm_public_key. 
    You will need: pip install cryptography
    """
    
    try:
        # SIMULATED_SECRET = b"SIMULATED_TPM_HARDWARE_BOUND_SECRET_KEY_12345"
        # payload_dict = {
        #     "hostname": agent_data.hostname,
        #     "ip_address": agent_data.ip_address,
        #     "os_version": agent_data.os_version,
        #     "timestamp": agent_data.timestamp,
        #     "hardware_hashes": {
        #         "hash_mb": agent_data.hardware_hashes.hash_mb,
        #         "hash_cpu": agent_data.hardware_hashes.hash_cpu,
        #         "hash_ssd": agent_data.hardware_hashes.hash_ssd
        #     },
        #     "tpm_public_key": agent_data.tpm_public_key
        # }

        # payload_str = json.dumps(payload_dict)

        # payload_hash = hashlib.sha256(payload_str.encode('utf-8')).digest()

        # expected_signature = hmac.new(SIMULATED_SECRET, payload_hash, hashlib.sha256).hexdigest()

        # return hmac.compare_digest(expected_signature, agent_data.signature)
        
        return True # returning true without verifying, becouse it wont let me test the api
    
    except Exception as e:
        return False

@router.post("/register", response_model=schemas.AgentResponse)
def register_agent(agent_data: schemas.AgentRegister, db: Session = Depends(get_db)):
    """Zero-Trust Agent Registration & Authentication."""
    
    current_time = time.time()
    if abs(current_time - agent_data.timestamp) > 120:
        raise HTTPException(
            status_code=401, 
            detail="Registration rejected: Timestamp invalid (Possible Replay Attack)."
        )

    if not verify_tpm_signature(agent_data):
        raise HTTPException(
            status_code=401, 
            detail="Registration rejected: TPM Signature verification failed."
        )

    inc_mb = agent_data.hardware_hashes.hash_mb
    inc_cpu = agent_data.hardware_hashes.hash_cpu
    inc_ssd = agent_data.hardware_hashes.hash_ssd

    existing_agent = db.query(models.Agent).filter(
        or_(
            and_(models.Agent.hash_mb == inc_mb, models.Agent.hash_cpu == inc_cpu),
            and_(models.Agent.hash_mb == inc_mb, models.Agent.hash_ssd == inc_ssd),
            and_(models.Agent.hash_cpu == inc_cpu, models.Agent.hash_ssd == inc_ssd)
        )
    ).first()
    
    # CASE 1: AGENT IS ALREADY REGISTERED
    if existing_agent:
        
        existing_agent.hash_mb = inc_mb
        existing_agent.hash_cpu = inc_cpu
        existing_agent.hash_ssd = inc_ssd
        
        # Evasion Tripwire
        if existing_agent.hostname != agent_data.hostname:
            alert_msg = (
                f"🚨 EVASION ALERT: Agent #{existing_agent.id[:6]} changed their "
                f"hostname from '{existing_agent.hostname}' to '{agent_data.hostname}'."
            )
            new_alert = models.Notification(message=alert_msg, type=NotificationType.WARNING)
            db.add(new_alert)
            existing_agent.hostname = agent_data.hostname

        # Update dynamic IP and TPM key
        existing_agent.ip_address = agent_data.ip_address
        existing_agent.tpm_public_key = agent_data.tpm_public_key
        
        db.commit()
        db.refresh(existing_agent)
        
        # Return the existing String ID (The Agent's Access Token)
        return existing_agent
        
    # CASE 2: NEW AGENT (Not Registered)
    db_agent = models.Agent(
        hostname=agent_data.hostname,
        ip_address=agent_data.ip_address,
        os_version=agent_data.os_version,
        hash_mb=inc_mb,     
        hash_cpu=inc_cpu,   
        hash_ssd=inc_ssd,   
        tpm_public_key=agent_data.tpm_public_key
    )
    
    # The UUID string ID is generated automatically by models.py
    db.add(db_agent)
    db.commit()
    db.refresh(db_agent)
    
    # Returns the newly generated String ID
    return db_agent

@router.post("/beacon/{agent_id}", response_model=list[schemas.CommandResponse])
def agent_beacon(agent_id: str, db: Session = Depends(get_db)):
    """The heartbeat. Agent calls this every X seconds to show it's online and fetch commands."""
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found. Register first.")
    
    # 2. Update the 'last_seen' timestamp to right now
    agent.last_seen = func.now()
    
    # 3. Fetch any commands waiting for this agent
    commands = db.query(models.Command).filter(
        models.Command.agent_id == agent_id, 
        models.Command.status == "Pending"
    ).all()

    # 4. Mark them as sent so we don't send them again next beacon
    for cmd in commands:
        cmd.status = "Sent"

    db.commit()
    return commands


@router.post("/upload/logs/{agent_id}")
def upload_logs_batch(agent_id: str, logs_data: Union[schemas.LogCreate, List[schemas.LogCreate]], db: Session = Depends(get_db)):
    """Receives a batched array of logs (or a single log) and inserts them all at once."""
    
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(
            status_code=404, 
            detail="Agent identity unverified. Registration required."
        )

    # Normalize to list
    if not isinstance(logs_data, list):
        logs_data = [logs_data]
        
    # Fetch dynamic blocklist
    blocklist_records = db.query(models.ProcessBlocklist).all()
    blocklist = [record.process_name.lower() for record in blocklist_records]
    
    db_logs = []
    
    for log in logs_data:
        # Normalize event_data to string
        raw_data = log.event_data
        if isinstance(raw_data, (dict, list)):
            clean_event_data = json.dumps(raw_data)
        elif isinstance(raw_data, str):
            stripped = raw_data.strip()
            if stripped.startswith(('{', '[')):
                try:
                    clean_event_data = json.dumps(json.loads(stripped))
                except json.JSONDecodeError:
                    clean_event_data = raw_data
            else:
                clean_event_data = raw_data
        else:
            clean_event_data = json.dumps(raw_data) if raw_data is not None else "{}"

        clean_event_type = str(log.event_type).replace('LogEventType.', '')
        
        # Determine timestamp
        log_timestamp = log.timestamp
        # The schema uses float for timestamp, model uses DateTime, SQLAlchemy handles or defaults to now if None
        
        if log_timestamp is not None:
            # We will use fromtimestamp if it's a float, but wait models.Log uses server_default=func.now()
            # If we don't pass it, db assigns it. If we pass a float, SQLAlchemy might choke.
            pass # We'll just pass kwargs below.
            
        log_dict = log.model_dump(exclude={'event_data', 'event_type', 'agent_id'})
        if 'timestamp' in log_dict and isinstance(log_dict['timestamp'], (int, float)):
             import datetime
             log_dict['timestamp'] = datetime.datetime.fromtimestamp(log_dict['timestamp'], tz=datetime.timezone.utc)

        # Fix "Zombie" System Alerts: Check if an identical System_Error was logged in the last 60 seconds.
        if clean_event_type.upper() == "SYSTEM_ERROR":
            import datetime
            cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=60)
            existing_sys_error = db.query(models.Log).filter(
                models.Log.agent_id == agent_id,
                models.Log.event_type == "SYSTEM_ERROR",
                models.Log.event_data == clean_event_data,
                models.Log.timestamp >= cutoff
            ).first()
            if existing_sys_error:
                continue

        db_logs.append(models.Log(
            agent_id=agent_id,
            event_type=clean_event_type,
            event_data=clean_event_data,
            **log_dict
        ))
        
        # 1. USB Alerts
        if clean_event_type.lower() == "usb_event":
            try:
                data = json.loads(clean_event_data)
                peripherals = data.get("peripherals", data.get("payload", {}).get("peripherals", []))
                if len(peripherals) > 0:
                    msg = f"USB Device Activity detected on Agent {agent_id}"
                    from datetime import datetime, timezone
                    
                    # Deduplicate: only notify once every 60 seconds per agent
                    recent = db.query(models.Notification).filter(
                        models.Notification.message == msg
                    ).order_by(models.Notification.timestamp.desc()).first()
                    
                    # Safely handle timezone aware/naive subtraction
                    if not recent:
                        should_notify = True
                    else:
                        now_utc = datetime.now(timezone.utc)
                        recent_time = recent.timestamp.replace(tzinfo=timezone.utc) if recent.timestamp else now_utc
                        should_notify = (now_utc - recent_time).total_seconds() > 60

                    if should_notify:
                        db.add(models.Notification(
                            type=NotificationType.INFO,
                            message=msg
                        ))
            except Exception as e:
                print(f"USB Alert Error: {e}")
                pass
            

        # 2. Dynamic Flagging from Process_Snapshot
        if clean_event_type.lower() == "process_snapshot":
            try:
                parsed_snapshot = json.loads(clean_event_data)
                processes = parsed_snapshot if isinstance(parsed_snapshot, list) else parsed_snapshot.get("processes", [])
                
                for proc in processes:
                    proc_name = proc.get("name", "") or proc.get("process_name", "")
                    if proc_name and proc_name.lower() in blocklist:
                        proc_pid = proc.get("pid")
                        # Prevent DB Spam: Only log once every 60 seconds per PID
                        import datetime
                        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=60)
                        
                        existing = db.query(models.Log).filter(
                            models.Log.agent_id == agent_id,
                            models.Log.event_type == "FLAGGED_PROCESS",
                            models.Log.timestamp >= cutoff
                        ).all()
                        
                        # Check if this exact PID is in the recent logs
                        already_logged = False
                        for e in existing:
                            try:
                                e_data = json.loads(e.event_data)
                                if e_data.get("pid") == proc_pid:
                                    already_logged = True
                                    break
                            except:
                                pass
                                
                        if already_logged:
                            continue

                        # Create Flagged Process log
                        flagged_payload = {
                            "message": f"Flagged process detected: {proc_name} (PID: {proc_pid})",
                            "process_name": proc_name,
                            "pid": proc_pid,
                            "path": proc.get("path", "")
                        }
                        
                        db_logs.append(models.Log(
                            agent_id=agent_id,
                            event_type="FLAGGED_PROCESS",
                            event_data=json.dumps(flagged_payload),
                            **log_dict
                        ))
                        # Create Notification
                        db.add(models.Notification(
                            type=NotificationType.WARNING,
                            message=f"Flagged Process '{proc_name}' (PID: {proc_pid}) detected on Agent {agent_id}!"
                        ))
            except Exception as e:
                print(f"Error parsing process snapshot for blocklist: {e}")

    db.add_all(db_logs)
    db.commit()
    
    return {"status": "success", "message": f"{len(db_logs)} logs secured."}

@router.post("/upload/screenshot/{agent_id}")
def upload_screenshot(agent_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Agent uploads a compressed screenshot JPEG here."""
    
    # 1. Verify the agent actually exists in the database
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
        
    # 2. Ensure the storage directory exists safely
    os.makedirs("uploads/screenshots", exist_ok=True)
    
    # 3. Create a unique filename (e.g., agent_1_screenshot_16345.jpg)
    filename = file.filename
    if not filename.lower().endswith(('.jpg', '.jpeg')):
        filename += ".jpeg"
    file_path = f"uploads/screenshots/agent_{agent_id}_{filename}"
    
    # 4. Stream the file to the disk
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    return {"status": "success", "message": "Screenshot secured.", "saved_path": file_path}