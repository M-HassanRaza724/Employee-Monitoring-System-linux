import { useEffect, useRef, useState } from "react";
import { BrowserRouter as Router, Routes, Route } from "react-router-dom";
import Sidebar from "./components/Sidebar";
import LogsTable from "./components/LogsTable";
import SystemOverview from "./components/SystemOverview";
import ActiveProcesses from "./components/ActiveProcesses";
import NotificationsPage from "./components/NotificationsPage";

export default function App() {
  // Notifications state (initially empty). We'll fetch from backend and subscribe to realtime updates.
  const [notifications, setNotifications] = useState([]);
  const eventSourceRef = useRef(null);
  const pollRef = useRef(null);

  const fetchNotifications = async () => {
    try {
      const res = await fetch("/api/admin/notifications");
      if (!res.ok) throw new Error("no notifications endpoint");
      const data = await res.json();
      if (Array.isArray(data)) setNotifications(data);
    } catch (err) {
      // endpoint missing or network error — silently ignore, polling may be used as fallback
    }
  };

  useEffect(() => {
    // Initial fetch
    fetchNotifications();

    // Try to open Server-Sent Events stream for realtime updates
    try {
      const es = new EventSource("/api/admin/notifications/stream");
      eventSourceRef.current = es;
      es.onmessage = (e) => {
        try {
          const payload = JSON.parse(e.data);
          // payload can be a single notification or an array
          if (Array.isArray(payload)) setNotifications(payload);
          else if (payload && payload.id) setNotifications((prev) => [payload, ...prev.filter((p) => p.id !== payload.id)]);
        } catch (err) {
          // ignore parse errors
        }
      };
      es.onerror = () => {
        // SSE failed; close and fall back to polling
        if (eventSourceRef.current) {
          eventSourceRef.current.close();
          eventSourceRef.current = null;
        }
        if (!pollRef.current) pollRef.current = setInterval(fetchNotifications, 5000);
      };
    } catch (err) {
      // EventSource not available in this environment — use polling
      if (!pollRef.current) pollRef.current = setInterval(fetchNotifications, 5000);
    }

    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, []);

  const markAsRead = async (id) => {
    // Optimistic UI update
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, isRead: true } : n)));

    // Attempt to inform backend (if endpoint exists)
    try {
      await fetch(`/api/admin/notifications/${id}/read`, { method: "POST" });
    } catch (err) {
      // ignore failures — keep optimistic update
    }
  };

  const unreadCount = notifications.reduce((acc, n) => acc + (!n.isRead ? 1 : 0), 0);

  return (
    <Router>
      <div className="min-h-screen bg-slate-950">
        <Sidebar unreadCount={unreadCount} />
        <main className="ml-64 min-h-screen bg-slate-950 px-10 py-8">
          <Routes>
            <Route
              path="/"
              element={
                <>
                  <h1 className="text-2xl font-semibold text-white">Dashboard Content</h1>
                  <div className="mt-6">
                    <SystemOverview />
                  </div>
                  <div className="mt-6">
                    <ActiveProcesses />
                  </div>
                  <div className="mt-6">
                    <LogsTable />
                  </div>
                </>
              }
            />

            <Route
              path="/notifications"
              element={
                <>
                  <h1 className="text-2xl font-semibold text-white">Notifications</h1>
                  <div className="mt-6">
                    <NotificationsPage notifications={notifications} markAsRead={markAsRead} />
                  </div>
                </>
              }
            />
          </Routes>
        </main>
      </div>
    </Router>
  );
}