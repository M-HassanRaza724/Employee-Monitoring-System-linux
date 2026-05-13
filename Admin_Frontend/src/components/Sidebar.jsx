import { Link } from "react-router-dom";

export default function Sidebar({ unreadCount = 0 }) {
  const navItems = [
    {
      label: "Dashboard",
      href: "/",
      icon: (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 12l9-9 9 9M5 10v10h5V14h4v6h5V10" />
        </svg>
      ),
    },
    {
      label: "Live Logs",
      href: "#live-logs",
      icon: (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path strokeLinecap="round" strokeLinejoin="round" d="M5 12h14M5 6h14M5 18h9" />
        </svg>
      ),
    },
    {
      label: "File Explorer",
      href: "#file-explorer",
      icon: (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 7h7l2 2h9v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z" />
        </svg>
      ),
    },
    {
      label: "Notifications",
      href: "/notifications",
      icon: (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path strokeLinecap="round" strokeLinejoin="round" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0 1 18 14.158V11a6 6 0 10-12 0v3.159c0 .538-.214 1.055-.595 1.436L4 17h5" />
        </svg>
      ),
    },
    {
      label: "Settings",
      href: "#settings",
      icon: (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zm8 2.5a7.95 7.95 0 0 0-.2-1.8l2.2-1.7-2-3.4-2.6 1a8.3 8.3 0 0 0-3.1-1.8l-.4-2.8H10l-.4 2.8a8.3 8.3 0 0 0-3.1 1.8l-2.6-1-2 3.4 2.2 1.7A7.95 7.95 0 0 0 4 12c0 .6.1 1.2.2 1.8L2 15.5l2 3.4 2.6-1a8.3 8.3 0 0 0 3.1 1.8l.4 2.8h4l.4-2.8a8.3 8.3 0 0 0 3.1-1.8l2.6 1 2-3.4-2.2-1.7c.1-.6.2-1.2.2-1.8z"
          />
        </svg>
      ),
    },
  ];

  return (
    <aside className="fixed left-0 top-0 z-40 flex h-screen w-64 flex-col border-r border-slate-800 bg-slate-950 text-slate-200">
      <div className="flex items-center gap-3 border-b border-slate-800 px-6 py-5">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-gradient-to-br from-emerald-400/20 to-cyan-400/20 text-emerald-300 ring-1 ring-emerald-400/40">
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
            <path strokeLinecap="round" strokeLinejoin="round" d="M4 7h16M7 12h10M10 17h4" />
          </svg>
        </div>
        <div>
          <p className="text-xs uppercase tracking-[0.25em] text-emerald-300/70">Stealth</p>
          <h1 className="text-lg font-semibold text-slate-100">Stealth C2</h1>
        </div>
      </div>

      <nav className="flex-1 px-4 py-6">
        <p className="px-3 text-xs font-semibold uppercase tracking-[0.3em] text-slate-500">Navigation</p>
        <ul className="mt-4 space-y-2">
          {navItems.map((item) => (
            <li key={item.label}>
              <Link
                to={item.href}
                className="group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-slate-300 transition hover:bg-slate-900/60 hover:text-cyan-300"
              >
                <span className="text-slate-500 transition group-hover:text-emerald-300">{item.icon}</span>
                <span>{item.label}</span>

                {item.label === "Notifications" && unreadCount > 0 && (
                  <span className="absolute right-4 top-1/2 -translate-y-1/2 flex items-center">
                    <span className="absolute inline-flex h-3 w-3 rounded-full bg-red-500 opacity-75 animate-ping" />
                    <span className="relative inline-flex h-3 w-3 rounded-full bg-red-500 ring-2 ring-red-700/40" />
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      <div className="border-t border-slate-800 px-6 py-4 text-xs text-slate-500">
        <p className="uppercase tracking-[0.25em]">Operator Console</p>
        <p className="mt-2 text-emerald-300/70">Secure channel active</p>
      </div>
    </aside>
  );
}
