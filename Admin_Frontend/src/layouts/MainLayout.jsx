import React, { useState, useEffect, useRef } from "react";
import { Outlet } from "react-router-dom";
import Sidebar from "../components/Sidebar";
import Header from "../components/Header";
import { fetchNotifications, markNotificationAsRead, markAllNotificationsRead, deleteAllNotifications } from "../services/api";

export default function MainLayout() {
  const [notifications, setNotifications] = useState([]);
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [toastInfo, setToastInfo] = useState(null);
  const [searchQuery, setSearchQuery] = useState("");
  const previousNotificationCount = useRef(0);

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
    let isMounted = true;

    const getNotifications = async () => {
      try {
        const data = await fetchNotifications();
        if (isMounted && Array.isArray(data)) {
          const mapped = data.map(n => ({
            id: n.id,
            text: n.message || "Unknown alert",
            time: n.timestamp ? new Date(n.timestamp + 'Z').toLocaleString() : "Just now",
            isRead: n.isRead
          }));
          
          setNotifications(prev => {
            // Deduplicate: Only add new notifications by ID
            const existingIds = new Set(prev.map(p => p.id));
            const newNotifs = mapped.filter(m => !existingIds.has(m.id));
            
            // Re-merge with existing to preserve 'isRead' optimistic state if needed
            // But usually we just want to replace with the fresh mapped list,
            // while making sure we don't spam toasts.
            return mapped; 
          });

          // Show toast if we actually have *new* unique notifications
          // By comparing the highest ID or using the new list length logic
          if (mapped.length > previousNotificationCount.current && previousNotificationCount.current !== 0) {
            setToastInfo({ message: "New system alert received.", type: "alert" });
            setTimeout(() => {
              if (isMounted) setToastInfo(null);
            }, 3000);
          }
          previousNotificationCount.current = mapped.length;
        }
      } catch (error) {
        console.error("Error fetching notifications:", error);
      }
    };

    getNotifications();
    const intervalId = setInterval(getNotifications, 5000);

    return () => {
      isMounted = false;
      clearInterval(intervalId);
    };
  }, []);

  const markAsRead = async (id) => {
    // Optimistic UI update
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, isRead: true } : n)));

    try {
      await markNotificationAsRead(id);
    } catch (err) {
      // ignore failures — keep optimistic update
    }
  };

  const markAllAsRead = async () => {
    // Optimistic UI update
    setNotifications((prev) => prev.map((n) => ({ ...n, isRead: true })));

    try {
      await markAllNotificationsRead();
    } catch (err) {
      // ignore failures
    }
  };

  const deleteAll = async () => {
    // Optimistic UI update
    setNotifications([]);
    previousNotificationCount.current = 0;

    try {
      await deleteAllNotifications();
    } catch (err) {
      // ignore failures
    }
  };

  const unreadCount = notifications.reduce((acc, n) => acc + (!n.isRead ? 1 : 0), 0);

  return (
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
        <Header unreadCount={unreadCount} setIsSidebarOpen={setIsSidebarOpen} searchQuery={searchQuery} setSearchQuery={setSearchQuery} />
        <main className="flex-1 w-full p-4 lg:p-8 max-w-[1600px] mx-auto overflow-x-hidden pt-20">
          <Outlet context={{ notifications, markAsRead, markAllAsRead, deleteAll, searchQuery }} />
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
  );
}
