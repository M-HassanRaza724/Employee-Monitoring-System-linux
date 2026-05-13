export default function NotificationsPage({ notifications = [], markAsRead }) {
  return (
    <section id="notifications" role="region" aria-label="Notifications" className="rounded-2xl border border-slate-800 bg-slate-900 p-6 text-slate-200 shadow-[0_0_40px_rgba(15,23,42,0.45)]">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.35em] text-slate-500">Notifications</p>
          <h2 className="mt-2 text-lg font-semibold text-slate-100">Recent Alerts</h2>
        </div>
      </div>

      <div className="mt-6 space-y-3">
        {notifications.length === 0 ? (
          <div className="rounded-lg bg-slate-800/40 px-4 py-3 text-slate-400">No notifications</div>
        ) : (
          notifications.map((n) => (
            <div
              key={n.id}
              className={`flex items-center justify-between gap-4 rounded-lg border border-slate-800 px-4 py-3 transition hover:shadow-[0_6px_30px_rgba(2,6,23,0.6)] ${
                n.isRead ? "bg-slate-800" : "bg-slate-800/70 border-l-4 border-l-red-400"
              }`}
            >
              <div className="flex items-start gap-3">
                <div className="flex-shrink-0">
                  <span className={`inline-flex h-8 w-8 items-center justify-center rounded-md ${n.isRead ? "bg-slate-800/60" : "bg-red-500/10 ring-1 ring-red-500/30"}`}>
                    <svg viewBox="0 0 24 24" className="h-5 w-5 text-red-400" fill="none" stroke="currentColor" strokeWidth="1.5">
                      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                  </span>
                </div>
                <div>
                  <p className="text-sm font-semibold text-slate-100">{n.message}</p>
                  <p className="mt-1 text-xs text-slate-400">{n.type.toUpperCase()} • {n.timestamp}</p>
                </div>
              </div>

              <div className="flex items-center gap-3">
                {!n.isRead && (
                  <button
                    onClick={() => markAsRead(n.id)}
                    className="rounded-md border border-red-500 bg-slate-900 px-3 py-2 text-xs font-semibold uppercase tracking-[0.14em] text-red-500 transition hover:bg-red-900 hover:text-red-200"
                  >
                    Mark as Read
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
