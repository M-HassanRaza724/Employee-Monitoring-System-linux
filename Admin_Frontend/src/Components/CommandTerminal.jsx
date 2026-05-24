import React, { useState, useEffect, useRef } from "react";
import { Maximize2, Loader2 } from "lucide-react";
import { issueRemoteCommand, fetchCommandHistory } from "../services/api";

export default function CommandTerminal({ agentId, onFullScreen, isFullScreen }) {
    const [input, setInput] = useState("");
    const [history, setHistory] = useState([
        "System initialized. Secure connection established.",
        "Waiting for remote commands..."
    ]);
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [cwdPrefix, setCwdPrefix] = useState(">");

    // Refs for smart localized scrolling
    const scrollContainerRef = useRef(null);
    const isScrolledUp = useRef(false);

    // Smart scroll handler: Restricts tracking to just the terminal div
    const handleScroll = (e) => {
        const { scrollTop, scrollHeight, clientHeight } = e.target;
        // If user is within 50px of the bottom, they are considered "at the bottom"
        const isNearBottom = scrollHeight - scrollTop - clientHeight < 50;
        isScrolledUp.current = !isNearBottom;
    };

    // Auto-scroll effect: Only scrolls the terminal, NEVER the whole window
    useEffect(() => {
        if (!isScrolledUp.current && scrollContainerRef.current) {
            // FIX: Using container.scrollTo() prevents the entire browser page from jumping!
            scrollContainerRef.current.scrollTo({
                top: scrollContainerRef.current.scrollHeight,
                behavior: "smooth"
            });
        }
    }, [history]);

    // Fetch command history
    useEffect(() => {
        let isMounted = true;

        const getHistory = async () => {
            if (!agentId) return;
            try {
                const response = await fetchCommandHistory({ agent_id: agentId });
                if (isMounted && response?.commands) {
                    const sortedCmds = response.commands.slice().reverse();
                    
                    if (response.commands.length > 0) {
                        const latest = response.commands[0];
                        if (['completed', 'failed', 'blocked'].includes(String(latest.status).toLowerCase())) {
                            setIsSubmitting(false);
                        }
                        
                        const latestWithCwd = response.commands.find(cmd => cmd.cwd);
                        if (latestWithCwd && latestWithCwd.cwd) {
                            setCwdPrefix(`${latestWithCwd.cwd}>`);
                        }
                    }

                    const newHistory = [
                        "System initialized. Secure connection established.",
                        "Waiting for remote commands..."
                    ];

                    sortedCmds.forEach(cmd => {
                        newHistory.push(`> ${cmd.command_string}`);
                        if (cmd.output) newHistory.push(cmd.output);
                        if (cmd.error) newHistory.push(`[SYSTEM ERROR] ${cmd.error}`);
                        if (cmd.blocked) newHistory.push(`[BLOCKED] ${cmd.blocked_reason || "Command blocked by security policy"}`);
                        if (cmd.status === "failed" || cmd.status === "Failed") newHistory.push(`[FAILED] Command execution failed.`);
                    });

                    setHistory(newHistory);
                }
            } catch (error) {
                console.error("Failed to fetch command history:", error);
            }
        };

        getHistory();
        const interval = setInterval(getHistory, 5000);

        return () => {
            isMounted = false;
            clearInterval(interval);
        };
    }, [agentId]);

    const [cmdHistory, setCmdHistory] = useState([]);
    const [historyIndex, setHistoryIndex] = useState(-1);
    const timeoutRef = useRef(null);

    // Handle typing and sending new commands
    const handleKeyDown = async (e) => {
        if (e.key === "ArrowUp") {
            e.preventDefault();
            if (cmdHistory.length > 0) {
                const nextIdx = historyIndex + 1 < cmdHistory.length ? historyIndex + 1 : historyIndex;
                setHistoryIndex(nextIdx);
                setInput(cmdHistory[cmdHistory.length - 1 - nextIdx]);
            }
        } else if (e.key === "ArrowDown") {
            e.preventDefault();
            if (historyIndex > 0) {
                const nextIdx = historyIndex - 1;
                setHistoryIndex(nextIdx);
                setInput(cmdHistory[cmdHistory.length - 1 - nextIdx]);
            } else if (historyIndex === 0) {
                setHistoryIndex(-1);
                setInput("");
            }
        } else if (e.key === "Enter" && input.trim()) {
            const cmdString = input.trim();
            setCmdHistory(prev => [...prev, cmdString]);
            setHistoryIndex(-1);
            setInput("");
            setIsSubmitting(true);

            // Optimistically add to UI immediately and force scroll to bottom
            setHistory(prev => [...prev, `${cwdPrefix} ${cmdString}`]);
            isScrolledUp.current = false; 

            // 15-second timeout safeguard
            if (timeoutRef.current) clearTimeout(timeoutRef.current);
            timeoutRef.current = setTimeout(() => {
                setIsSubmitting(false);
                setHistory(prev => [...prev, `[SYSTEM ERROR] Command timed out after 15 seconds.`]);
            }, 15000);

            try {
                await issueRemoteCommand(agentId, cmdString);
            } catch (error) {
                if (timeoutRef.current) clearTimeout(timeoutRef.current);
                setHistory(prev => [...prev, `[SYSTEM ERROR] Failed to send command: ${error.message}`]);
                setIsSubmitting(false);
            }
        }
    };

    // Clear timeout if status changes externally
    useEffect(() => {
        if (!isSubmitting && timeoutRef.current) {
            clearTimeout(timeoutRef.current);
        }
    }, [isSubmitting]);

    const content = (
        <div className={`flex flex-col rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm overflow-hidden bg-slate-950 dark:bg-black ${isFullScreen ? 'w-full h-full' : 'h-[400px]'}`}>
            
            {/* Terminal Header */}
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-3 bg-slate-50 dark:bg-slate-900/50 shrink-0">
                <div className="flex items-center gap-2">
                    <div className="flex space-x-1.5">
                        <div className="h-3 w-3 rounded-full bg-red-500/80"></div>
                        <div className="h-3 w-3 rounded-full bg-yellow-500/80"></div>
                        <div className="h-3 w-3 rounded-full bg-green-500/80"></div>
                    </div>
                    <h3 className="ml-2 font-semibold text-slate-800 dark:text-slate-200">Remote Shell</h3>
                </div>
                {onFullScreen && (
                    <button onClick={() => onFullScreen('terminal')} className="text-slate-400 hover:text-slate-200 transition-colors">
                        <Maximize2 className="h-4 w-4" />
                    </button>
                )}
            </div>

            {/* Terminal Body */}
            <div 
                ref={scrollContainerRef}
                onScroll={handleScroll}
                className="flex-1 flex flex-col p-4 font-mono text-sm text-emerald-500 overflow-y-auto [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-slate-900 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-emerald-900/50"
            >
                {/* History Output Area */}
                <div className="flex flex-col space-y-1 pb-2">
                    {history.map((line, idx) => {
                        let textColorClass = "text-emerald-500/80"; 
                        
                        if (line.startsWith(">")) textColorClass = "text-emerald-300 font-bold";
                        else if (line.startsWith("[FAILED]") || line.startsWith("[SYSTEM ERROR]")) textColorClass = "text-red-400";
                        else if (line.startsWith("[BLOCKED]")) textColorClass = "text-yellow-400";
                        
                        return (
                            <div key={idx} className={`${textColorClass} whitespace-pre-wrap break-words`}>
                                {line}
                            </div>
                        );
                    })}
                </div>
                
                {/* Spacer to push input to bottom if there's very little history */}
                <div className="flex-1" />

                {/* Input Field */}
                <div className="mt-2 flex items-center gap-2 text-emerald-400 shrink-0">
                    {!isSubmitting ? (
                        <>
                            <span className="font-bold">{cwdPrefix}</span>
                            <input
                                type="text"
                                value={input}
                                onChange={(e) => setInput(e.target.value)}
                                onKeyDown={handleKeyDown}
                                disabled={!agentId}
                                className="flex-1 bg-transparent outline-none border-none text-emerald-300 placeholder-emerald-800/50 focus:ring-0"
                                placeholder={!agentId ? "No agent selected..." : "Enter command..."}
                                autoComplete="off"
                                spellCheck="false"
                            />
                        </>
                    ) : (
                        <div className="flex items-center gap-2 text-emerald-500/50 animate-pulse">
                            <Loader2 className="h-4 w-4 animate-spin" />
                            <span className="text-sm italic">Executing remote command...</span>
                        </div>
                    )}
                </div>
            </div>
        </div>
    );

    if (isFullScreen) {
        return (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-6 backdrop-blur-sm">
                <div className="relative w-full h-full max-w-5xl max-h-[90vh]">
                    {content}
                </div>
            </div>
        );
    }

    return content;
}