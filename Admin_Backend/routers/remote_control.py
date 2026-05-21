"""
routers/remote_command.py — Remote Shell Command API Routes

These endpoints handle the full lifecycle of remote CMD commands:
1. Admin issues a command → stored as "pending"
2. Endpoint polls for pending commands → gets them, marks as "executing"
3. Endpoint submits result → stored, status updated to "completed/blocked/failed"
4. Admin views history → retrieves past commands with results

Integration with your existing agent.py:
    - This router uses the same database session and authentication
    - Agent identity is verified via agent_id foreign key
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from datetime import datetime, timezone
from typing import Optional

import models
import schemas
from database import get_db

# Prefix: /api/remote-commands
router = APIRouter(prefix="/api/remote-commands", tags=["Remote Shell Commands"])


@router.post("/issue", response_model=schemas.RemoteCommandResponse)
def issue_remote_command(
    cmd_data: schemas.RemoteCommandIssue,
    db: Session = Depends(get_db),
):
    """
    [ADMIN ENDPOINT] Issue a remote shell command to a specific agent.
    
    The command is stored with status "pending". The endpoint will pick
    it up on its next beacon cycle.
    
    Args:
        cmd_data.agent_id: Target agent's ID
        cmd_data.command_string: The command to execute (e.g., "dir C:\\Users")
        cmd_data.issued_by: Admin identifier for audit trail
    
    Returns:
        The created command record with status="pending"
    """
    # 1. Verify the agent exists
    agent = db.query(models.Agent).filter(models.Agent.id == cmd_data.agent_id).first()
    if not agent:
        raise HTTPException(
            status_code=404,
            detail=f"Agent with ID {cmd_data.agent_id} not found. Has it registered?",
        )
    
    # 2. Create the command record
    db_cmd = models.RemoteCommand(
        agent_id=cmd_data.agent_id,
        command_string=cmd_data.command_string,
        status="pending",
        issued_by=cmd_data.issued_by,
    )
    db.add(db_cmd)
    db.commit()
    db.refresh(db_cmd)
    
    return db_cmd


@router.get("/pending", response_model=list[schemas.RemoteCommandResponse])
def get_pending_commands(
    agent_id: str = Query(..., description="Agent ID to fetch commands for"),
    db: Session = Depends(get_db),
):
    """
    [ENDPOINT ENDPOINT] Fetch all pending commands for a specific agent.
    
    Called by the endpoint on each beacon cycle. Returns all commands
    with status="pending", then marks them as "executing" so they are
    not sent again on the next poll.
    
    Args:
        agent_id: The endpoint's agent ID (passed as query parameter)
    
    Returns:
        List of pending commands (empty list if none)
    """
    # 1. Verify agent exists
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
    
    # 2. Fetch all pending commands for this agent
    pending_cmds = db.query(models.RemoteCommand).filter(
        models.RemoteCommand.agent_id == agent_id,
        models.RemoteCommand.status == "pending",
    ).all()
    
    # 3. Atomically mark them as "executing" to prevent duplicate delivery
    for cmd in pending_cmds:
        cmd.status = "executing"
    db.commit()
    
    return pending_cmds


@router.patch("/{command_id}/result", response_model=schemas.RemoteCommandResponse)
def submit_command_result(
    command_id: int,
    result: schemas.RemoteCommandResult,
    db: Session = Depends(get_db),
):
    """
    [ENDPOINT ENDPOINT] Submit the execution result of a remote command.
    
    Called by the endpoint after executing the command. Stores stdout,
    stderr, exit code, execution time, and updates the status.
    
    Args:
        command_id: The ID of the command being completed
        result: The execution result payload
    
    Returns:
        The updated command record with status="completed" (or "blocked"/"failed")
    """
    # 1. Find the command
    db_cmd = db.query(models.RemoteCommand).filter(
        models.RemoteCommand.id == command_id
    ).first()
    
    if not db_cmd:
        raise HTTPException(status_code=404, detail="Command not found.")
    
    # 2. Determine final status
    if result.blocked:
        final_status = "blocked"
    elif result.exit_code == -2:
        final_status = "failed"  # Timeout
    elif result.exit_code == -3:
        final_status = "failed"  # Unexpected error
    elif result.exit_code == 0:
        final_status = "completed"
    else:
        final_status = "failed"  # Non-zero exit code
    
    # 3. Update the command record with results
    db_cmd.status = final_status
    db_cmd.output = result.output
    db_cmd.error = result.error
    db_cmd.exit_code = result.exit_code
    db_cmd.execution_time_ms = result.execution_time_ms
    db_cmd.cwd = result.cwd
    db_cmd.blocked = 1 if result.blocked else 0
    db_cmd.blocked_reason = result.blocked_reason
    db_cmd.completed_at = datetime.now(timezone.utc)
    
    db.commit()
    db.refresh(db_cmd)
    
    return db_cmd


@router.get("/history", response_model=schemas.RemoteCommandList)
def get_command_history(
    agent_id: Optional[str] = Query(None, description="Filter by agent ID"),
    status: Optional[str] = Query(None, description="Filter by status (pending, completed, blocked, failed)"),
    limit: int = Query(50, ge=1, le=200, description="Number of records to return"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
):
    """
    [ADMIN ENDPOINT] View remote command execution history.
    
    Supports filtering by agent_id and/or status, with pagination.
    Ordered by most recent first.
    
    Args:
        agent_id: Optional — filter to a specific agent
        status: Optional — filter by status
        limit: Max records to return (default 50, max 200)
        offset: Pagination offset
    
    Returns:
        {
            "commands": [...],
            "total": 123
        }
    """
    # Build the query with optional filters
    query = db.query(models.RemoteCommand)
    
    if agent_id is not None:
        query = query.filter(models.RemoteCommand.agent_id == agent_id)
    if status is not None:
        query = query.filter(models.RemoteCommand.status == status)
    
    # Get total count before pagination
    total = query.count()
    
    # Order by most recent, apply pagination
    commands = (
        query
        .order_by(desc(models.RemoteCommand.issued_at))
        .offset(offset)
        .limit(limit)
        .all()
    )
    
    return {
        "commands": commands,
        "total": total,
    }


@router.get("/{command_id}", response_model=schemas.RemoteCommandResponse)
def get_command_detail(
    command_id: int,
    db: Session = Depends(get_db),
):
    """
    [ADMIN ENDPOINT] Get full details of a single remote command.
    
    Used by the admin dashboard to view the full output of a specific command.
    
    Args:
        command_id: The command's ID
    
    Returns:
        Full command record with output, error, execution details
    """
    db_cmd = db.query(models.RemoteCommand).filter(
        models.RemoteCommand.id == command_id
    ).first()
    
    if not db_cmd:
        raise HTTPException(status_code=404, detail="Command not found.")
    
    return db_cmd