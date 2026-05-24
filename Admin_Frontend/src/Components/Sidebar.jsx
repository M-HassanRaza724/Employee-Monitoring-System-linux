import { NavLink } from "react-router-dom";
import { Menu, Shield } from "lucide-react";

export default function Sidebar({ isOpen, setIsOpen, onGenerateReport }) {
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
      label: "Employees",
      href: "/employees",
      icon: (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path strokeLinecap="round" strokeLinejoin="round" d="M5 12h14M5 6h14M5 18h9" />
        </svg>
      ),
    },
    {
      label: "Process Policies",
      href: "/policies",
      icon: <Shield className="h-5 w-5" />,
    },
    {
      label: "Global Report",
      isAction: true,
      onClick: () => window.open('/report', '_blank'),
      icon: (
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5.586a1 1 0 0 1 .707.293l5.414 5.414a1 1 0 0 1 .293.707V19a2 2 0 0 1-2 2z" />
        </svg>
      ),
    },
  ];

  return (
    <aside className={`fixed inset-y-0 left-0 z-40 flex h-screen w-64 flex-col border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] text-slate-600 dark:text-slate-200 transform transition-transform duration-300 ease-in-out ${isOpen ? 'translate-x-0' : '-translate-x-full'}`}>
      <div className="flex items-center border-b border-slate-200 dark:border-slate-800 p-4">
        <button
          onClick={() => setIsOpen(false)}
          className="p-2 text-slate-500 dark:text-slate-400 hover:text-cyan-600 dark:hover:text-cyan-300 hover:bg-slate-100 dark:hover:bg-slate-900 rounded-lg transition-colors"
          aria-label="Close sidebar"
        >
          <Menu className="w-6 h-6" />
        </button>
      </div>

      <nav className="flex-1 px-4 py-4">
        <p className="px-3 text-xs font-semibold uppercase tracking-[0.3em] text-slate-500 dark:text-slate-400">Navigation</p>
        <ul className="mt-4 space-y-2">
          {navItems.map((item) => (
            <li key={item.label}>
              {item.isAction ? (
                <button
                  onClick={() => {
                    setIsOpen(false);
                    if (item.onClick) {
                      item.onClick();
                    } else if (onGenerateReport) {
                      onGenerateReport();
                    }
                  }}
                  className="w-full text-left group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-900/60 hover:text-cyan-600 dark:hover:text-cyan-300"
                >
                  <span className="text-slate-400 dark:text-slate-500 transition group-hover:text-emerald-600 dark:group-hover:text-emerald-300">{item.icon}</span>
                  <span>{item.label}</span>
                </button>
              ) : (
                <NavLink
                  to={item.href}
                  onClick={() => setIsOpen(false)}
                  className={({ isActive }) =>
                    `group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                      isActive
                        ? "bg-slate-200 dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                        : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-900/60 hover:text-cyan-600 dark:hover:text-cyan-300"
                    }`
                  }
                >
                  <span className="text-slate-400 dark:text-slate-500 transition group-hover:text-emerald-600 dark:group-hover:text-emerald-300">{item.icon}</span>
                  <span>{item.label}</span>
                </NavLink>
              )}
            </li>
          ))}
        </ul>
      </nav>

      <div className="border-t border-slate-200 dark:border-slate-800 px-6 py-4 text-xs text-slate-500">
        <p className="uppercase tracking-[0.25em]">Operator Console</p>
        <p className="mt-2 text-emerald-600/70 dark:text-emerald-300/70">Secure channel active</p>
      </div>
    </aside>
  );
}
