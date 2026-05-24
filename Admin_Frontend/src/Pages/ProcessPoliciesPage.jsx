import React, { useState, useEffect } from "react";
import { Shield, Plus, Trash2, Loader2, AlertCircle } from "lucide-react";
import { fetchBlocklist, addToBlocklist, removeFromBlocklist } from "../services/api";

export default function ProcessPoliciesPage() {
    const [blocklist, setBlocklist] = useState([]);
    const [isLoading, setIsLoading] = useState(true);
    const [processName, setProcessName] = useState("");
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [error, setError] = useState(null);

    const loadBlocklist = async () => {
        setIsLoading(true);
        const data = await fetchBlocklist();
        setBlocklist(data);
        setIsLoading(false);
    };

    useEffect(() => {
        loadBlocklist();
    }, []);

    const handleAdd = async (e) => {
        e.preventDefault();
        if (!processName.trim()) return;
        
        setIsSubmitting(true);
        setError(null);
        try {
            const result = await addToBlocklist(processName.trim());
            if (result) {
                setProcessName("");
                await loadBlocklist();
            } else {
                setError("Failed to add process. It may already be blocked.");
            }
        } catch (err) {
            setError("An error occurred.");
        } finally {
            setIsSubmitting(false);
        }
    };

    const handleRemove = async (id) => {
        const result = await removeFromBlocklist(id);
        if (result) {
            await loadBlocklist();
        }
    };

    return (
        <section className="mt-6 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] p-6 shadow-[0_0_40px_rgba(15,23,42,0.45)]">
            <header className="flex items-center gap-3">
                <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-cyan-500/10 border border-cyan-500/20">
                    <Shield className="h-6 w-6 text-cyan-500" />
                </div>
                <div>
                    <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
                        Process Execution Policies
                    </h1>
                    <p className="text-sm text-slate-500 dark:text-slate-400">
                        Manage the dynamic blocklist to automatically kill restricted applications and generate security alerts.
                    </p>
                </div>
            </header>

            <section className="flex flex-col gap-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] p-6 shadow-[0_0_40px_rgba(15,23,42,0.45)]">
                <form onSubmit={handleAdd} className="flex gap-3">
                    <input
                        type="text"
                        value={processName}
                        onChange={(e) => setProcessName(e.target.value)}
                        placeholder="Enter process name (e.g., msedge.exe)"
                        className="flex-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-[#090e17] px-4 py-2.5 text-sm text-slate-900 dark:text-slate-100 focus:border-cyan-500 focus:outline-none focus:ring-1 focus:ring-cyan-500 font-mono"
                        disabled={isSubmitting}
                    />
                    <button
                        type="submit"
                        disabled={isSubmitting || !processName.trim()}
                        className="flex items-center gap-2 rounded-lg bg-cyan-600 px-6 py-2.5 text-sm font-semibold text-white transition-all hover:bg-cyan-500 focus:ring-2 focus:ring-cyan-500 focus:ring-offset-2 focus:ring-offset-slate-900 disabled:opacity-50"
                    >
                        {isSubmitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
                        Add to Blocklist
                    </button>
                </form>
                {error && (
                    <div className="flex items-center gap-2 text-sm text-red-500 mt-2">
                        <AlertCircle className="h-4 w-4" />
                        {error}
                    </div>
                )}
            </section>

            <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-[0_0_40px_rgba(15,23,42,0.45)] overflow-hidden">
                <div className="border-b border-slate-200 dark:border-slate-800 px-6 py-4 bg-slate-50 dark:bg-slate-900/50">
                    <h2 className="font-semibold text-slate-800 dark:text-slate-200">Blocked Processes</h2>
                </div>
                <div className="p-0 overflow-x-auto">
                    {isLoading ? (
                        <div className="flex justify-center items-center py-12">
                            <Loader2 className="h-6 w-6 animate-spin text-slate-400" />
                        </div>
                    ) : blocklist.length === 0 ? (
                        <div className="flex flex-col items-center justify-center py-16 text-slate-500">
                            <Shield className="h-12 w-12 text-slate-200 dark:text-slate-800 mb-4" />
                            <p>No blocked processes currently defined.</p>
                        </div>
                    ) : (
                        <table className="w-full text-left text-sm whitespace-nowrap">
                            <thead className="bg-white dark:bg-[#0f172a] text-slate-500 dark:text-slate-400 border-b border-slate-100 dark:border-slate-800/60">
                                <tr>
                                    <th className="px-6 py-4 font-medium uppercase tracking-wider text-xs">Process Name</th>
                                    <th className="px-6 py-4 font-medium uppercase tracking-wider text-xs">Added By</th>
                                    <th className="px-6 py-4 font-medium uppercase tracking-wider text-xs">Date Added</th>
                                    <th className="px-6 py-4 font-medium text-right uppercase tracking-wider text-xs">Action</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                                {blocklist.map((item) => (
                                    <tr key={item.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/30 transition-colors">
                                        <td className="px-6 py-4 font-mono font-bold text-red-600 dark:text-red-400">
                                            {item.process_name}
                                        </td>
                                        <td className="px-6 py-4 text-slate-600 dark:text-slate-300">
                                            {item.added_by}
                                        </td>
                                        <td className="px-6 py-4 text-slate-500 text-xs">
                                            {new Date(item.created_at).toLocaleString()}
                                        </td>
                                        <td className="px-6 py-4 text-right">
                                            <button
                                                onClick={() => handleRemove(item.id)}
                                                className="inline-flex items-center gap-1.5 text-xs font-semibold text-red-500 hover:text-red-600 bg-red-50 dark:bg-red-900/20 hover:bg-red-100 dark:hover:bg-red-900/40 px-3 py-2 rounded-md transition-colors"
                                            >
                                                <Trash2 className="h-3.5 w-3.5" />
                                                Remove
                                            </button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    )}
                </div>
            </section>
        </section>
    );
}
