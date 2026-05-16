import { useEffect, useRef, useState } from "react";
import { BrowserRouter as Router, Routes, Route } from "react-router-dom";
import Sidebar from "./components/Sidebar";
import Dashboard from "./components/Dashboard";
import EmployeeScreen from "./components/EmployeeScreen";
import NotificationsPage from "./components/NotificationsPage";
import Header from "./components/Header";

export default function App() {
  // Notifications state (initialized with dummy data).
  const [notifications, setNotifications] = useState([
    { id: 1, text: "Unauthorized login attempt on bsmith_dev", time: "2m ago", isRead: false },
    { id: 2, text: "High memory usage detected on jdoe_admin (98%)", time: "15m ago", isRead: false },
    { id: 3, text: "USB Mass Storage connected on asmith_hr", time: "1h ago", isRead: false },
    { id: 4, text: "Agent connection lost: mjohnson_sales", time: "3h ago", isRead: true }
  ]);
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [toastInfo, setToastInfo] = useState(null);

  const handleGenerateReport = () => {
    setToastInfo({ message: "Initiating global system report...", type: "loading" });
    setTimeout(() => {
      setToastInfo({ message: "Report generated successfully.", type: "success" });
      setTimeout(() => {
        setToastInfo(null);
      }, 3000);
    }, 2500);
  };

  useEffect(() => {
    const timer = setTimeout(() => {
      const newAlert = {
        id: Date.now(),
        text: "CRITICAL: Unauthorized access blocked on WIN-B3487GH",
        time: "Just now",
        isRead: false
      };
      
      setNotifications(prev => [newAlert, ...prev]);
      setToastInfo({ message: "New Alert: Unauthorized access blocked...", type: "alert" });
      
      setTimeout(() => {
        setToastInfo(null);
      }, 3000);
    }, 5000);

    return () => clearTimeout(timer);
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
      <div className="min-h-screen bg-slate-50 dark:bg-[#090e17] transition-colors">
        {/* Overlay Backdrop */}
        {isSidebarOpen && (
          <div
            className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm transition-opacity"
            onClick={() => setIsSidebarOpen(false)}
            aria-hidden="true"
          />
        )}

        <Sidebar isOpen={isSidebarOpen} setIsOpen={setIsSidebarOpen} onGenerateReport={handleGenerateReport} />
        
        <div className="min-h-screen flex flex-col w-full">
          <Header unreadCount={unreadCount} setIsSidebarOpen={setIsSidebarOpen} />
          <main className="flex-1 px-10 py-8 text-slate-900 dark:text-slate-100">
            <Routes>
              <Route
                path="/"
                element={<Dashboard />}
              />
              <Route
                path="/employees"
                element={<EmployeeScreen />}
              />

            <Route
              path="/notifications"
              element={
                <>
                  <h1 className="text-2xl font-semibold text-slate-900 dark:text-slate-100">Notifications</h1>
                  <div className="mt-6">
                    <NotificationsPage notifications={notifications} markAsRead={markAsRead} />
                  </div>
                </>
              }
            />
          </Routes>
        </main>
        </div>

        {/* Toast Notification */}
        {toastInfo && (
          <div className="fixed bottom-6 right-6 z-50 translate-y-0 transition-all duration-300 ease-out animate-in slide-in-from-bottom-5 fade-in">
            <div className={`flex items-center gap-3 rounded-lg border bg-white dark:bg-[#0f172a] px-4 py-3 shadow-xl ${
              toastInfo.type === 'loading' 
                ? 'border-yellow-500/30' 
                : toastInfo.type === 'alert'
                ? 'border-red-500/50'
                : 'border-emerald-500/30'
            }`}>
              {toastInfo.type === 'loading' ? (
                <div className="h-4 w-4 flex-shrink-0 animate-spin rounded-full border-2 border-yellow-500 border-t-transparent" />
              ) : toastInfo.type === 'alert' ? (
                <div className="flex h-4 w-4 flex-shrink-0 items-center justify-center rounded-full bg-red-500/20">
                  <div className="h-2 w-2 rounded-full bg-red-500 animate-pulse" />
                </div>
              ) : (
                <div className="flex h-4 w-4 flex-shrink-0 items-center justify-center rounded-full bg-emerald-500/20">
                  <div className="h-2 w-2 rounded-full bg-emerald-500" />
                </div>
              )}
              <p className={`text-sm font-medium ${
                toastInfo.type === 'loading' 
                  ? 'text-yellow-400' 
                  : toastInfo.type === 'alert'
                  ? 'text-red-400'
                  : 'text-emerald-400'
              }`}>
                {toastInfo.message}
              </p>
            </div>
          </div>
        )}
      </div>
    </Router>
  );
}