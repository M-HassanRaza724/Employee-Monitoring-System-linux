List of Allowed Commands & What They Do
For security, we built a strict Allowlist into the endpoint engine (remote_shell.py). The endpoint will completely reject any command not on this list.

1. Navigation & Directories
   dir — Lists all files and folders in your current directory.
   cd <path> — Changes your current directory (e.g. cd Desktop, cd C:\). Yes, this persists across commands!
   tree — Shows a graphical tree structure of folders.
   where <filename> — Finds where a specific file or program is located.
2. File Manipulation
   mkdir <name> or md <name> — Creates a new folder.
   rmdir /s /q <name> or rd /s /q <name> — Deletes a folder and all its contents quietly.
   del /q <file> or erase /q <file> — Deletes a file quietly.
   copy <source> <dest> — Copies a file.
   move <source> <dest> — Moves a file.
   ren <old> <new> — Renames a file.
3. Reading Files
   type <filename> — Prints the contents of a text file directly into your terminal.
   more <filename> — Reads a file (acts exactly like type in our shell).
   findstr "<text>" — Searches for specific text inside a file.
4. System & Process Info
   whoami — Tells you the exact Windows user account the Endpoint service is running under (usually NT AUTHORITY\SYSTEM).
   tasklist — Lists all currently running Windows processes and their RAM usage.
   systeminfo — Dumps full specs of the laptop (OS version, RAM, boot time, etc).
   hostname — Shows the computer's network name.
5. Network Diagnostics
   ipconfig /all — Shows all network adapters, IP addresses, and MAC addresses.
   ping <website/IP> — Checks if the computer has internet access or can reach a specific IP.
   netstat -ano — Lists all active network connections and the process IDs (PIDs) making them.
   nslookup <website> — Checks DNS resolution.
6. Presentation / Utility
   cls — (Not implemented locally in the React UI yet, but recognized by backend).
   echo <text> — Prints text.
