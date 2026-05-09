from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import models
from database import engine, Base
from routers import agent, dashboard
from fastapi.staticfiles import StaticFiles

# This single line auto-creates your SQLite database file and all the tables!
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Stealth C2 Server", version="1.0")

# Allow the React frontend to communicate with this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In a real production environment, you'd lock this down to specific IPs
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Connect the agent router we just built
app.include_router(agent.router)
app.include_router(dashboard.router)

@app.get("/")
def root():
    return {"status": "Active", "message": "C2 Server is listening."}