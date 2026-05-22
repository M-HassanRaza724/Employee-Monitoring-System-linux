import { Maximize2, Loader2 } from "lucide-react";
import { useState, useEffect, useRef } from "react";
import { issueRemoteCommand, fetchCommandHistory } from "../services/api";


export default function CommandTerminal({ agentId, onFullScreen, isFullScreen }) {
	const [input, setInput] = useState("");
	const [history, setHistory] = useState([
		"System initialized. Secure connection established.",
		"Waiting for remote commands..."
	]);
	const [isSubmitting, setIsSubmitting] = useState(false);
	// agentId is supplied by parent route
	const terminalEndRef = useRef(null);

	// Auto-scroll to bottom when history updates
	useEffect(() => {
		if (terminalEndRef.current) {
			terminalEndRef.current.scrollIntoView({ behavior: "smooth" });
		}
	}, [history]);

	useEffect(() => {
		let isMounted = true;

		const getHistory = async () => {
			if (!agentId) return;
			try {
				const response = await fetchCommandHistory({ agent_id: agentId });
				if (isMounted && response?.commands) {
					// Backend returns descending (newest first). We need ascending (oldest first) for terminal
					const sortedCmds = response.commands.slice().reverse();
					
					const newHistory = [
						"System initialized. Secure connection established.",
						"Waiting for remote commands..."
					];
					
					sortedCmds.forEach(cmd => {
						newHistory.push(`> ${cmd.command_string}`);
						
						if (cmd.status === "pending" || cmd.status === "executing") {
							newHistory.push(`Execution pending...`);
						} else if (cmd.status === "completed") {
							if (cmd.output) {
								const lines = cmd.output.split('\n');
								lines.forEach(l => {
									// Ignore empty trailing lines
									if (l.trim() !== "") newHistory.push(l);
								});
							} else {
								newHistory.push(`[Command completed successfully]`);
							}
						} else if (cmd.status === "failed") {
							newHistory.push(`[FAILED] ${cmd.error || "Unknown error"}`);
						} else if (cmd.status === "blocked") {
							newHistory.push(`[BLOCKED] ${cmd.blocked_reason || "Action not permitted"}`);
						}
					});
					
					setHistory(newHistory);
				}
			} catch (error) {
				console.error("Failed to fetch command history", error);
			}
		};

		getHistory();
		const intervalId = setInterval(getHistory, 2000);

		return () => {
			isMounted = false;
			clearInterval(intervalId);
		};
	}, [agentId]);

	const handleKeyDown = async (e) => {
		if (e.key === "Enter" && input.trim() !== "" && !isSubmitting) {
			const cmd = input.trim();
			setInput("");
			if (!agentId) return;
			setIsSubmitting(true);
			
			// Optimistic UI update
			setHistory((prev) => [...prev, `> ${cmd}`, `Command '${cmd}' issued. Waiting for agent...`]);
			
			try {
				await issueRemoteCommand(agentId, cmd);
			} catch (error) {
				setHistory((prev) => [...prev, `[SYSTEM ERROR] Failed to deliver command.`]);
			} finally {
				setIsSubmitting(false);
			}
		}
	};

	return (
		<section className={`flex flex-col ${isFullScreen ? 'h-full' : 'h-[400px]'} rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-[0_0_40px_rgba(15,23,42,0.55)] overflow-hidden`}>
			<div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50 px-6 py-4 shrink-0">
				<div>
					<p className="text-xs font-semibold uppercase tracking-[0.35em] text-slate-500 dark:text-slate-400">Remote Shell</p>
					<h2 className="mt-2 text-xl font-semibold text-slate-900 dark:text-slate-100">Command Terminal</h2>
				</div>
				{!isFullScreen && (
					<button
						className="text-red-500 hover:text-red-400 transition-colors"
						title="Full Screen"
						aria-label="Full Screen"
						onClick={onFullScreen}
					>
						<Maximize2 className="h-5 w-5" />
					</button>
				)}
			</div>

			<div className="flex-1 flex flex-col bg-slate-950 dark:bg-black p-4 font-mono text-sm text-emerald-500 overflow-y-auto [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-slate-900 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-emerald-900/50">
				<div className="flex-1 flex flex-col justify-end space-y-1">
					{history.map((line, idx) => (
						<div key={idx} className={`${line.startsWith('>') ? 'text-emerald-300' : 'text-emerald-500/80'} ${line.startsWith('[FAILED]') || line.startsWith('[SYSTEM ERROR]') ? 'text-red-400' : ''} ${line.startsWith('[BLOCKED]') ? 'text-yellow-400' : ''} whitespace-pre-wrap`}>
							{line}
						</div>
					))}
					<div ref={terminalEndRef} />
				</div>
				<div className="mt-2 flex items-center gap-2 text-emerald-400">
					<span>{'>'}</span>
					<input
						type="text"
						value={input}
						onChange={(e) => setInput(e.target.value)}
						onKeyDown={handleKeyDown}
						disabled={isSubmitting}
						className="flex-1 bg-transparent outline-none focus:ring-0 text-emerald-400 caret-emerald-400 placeholder:text-emerald-800 disabled:opacity-50"
						placeholder={isSubmitting ? "Executing..." : "Enter command..."}
						spellCheck="false"
						autoComplete="off"
					/>
					{isSubmitting && <Loader2 className="h-4 w-4 animate-spin text-emerald-500" />}
				</div>
			</div>
		</section>
	);
}
