# Saad
```
Don't touch this file, i will be writing the stuff that i used in the project here, You can make one of your own if you want to.
This will help you guys as well, and laso will help in documentation later.
```


# ctype
```
Python is written in C, and Windows is written in C/C++. Normally, Python has a safe little "sandbox" it plays in. ctypes is a built-in Python library that lets you punch a hole in that sandbox and talk directly to the core files of the Windows Operating System, just like a native C program would.
```


## Dll (Dynamic Link Libraries)
```
user32.dll: Controls the user interface. Used to read the clipboard, track keyboard events, and see what window is currently active.

kernel32.dll: Controls the heavy machinery. Used to manage memory, list running processes (for kill switch), interaction with hardware.
Controls the heavy machinery. You will use this to manage memory, list running processes (for your kill switch), and interact with hardware.

advapi32.dll: Controls security and the registry. You will use this later if you need to check admin privileges.

gdi3.dll:

```

## service_watchdog.py
```
This will be the engine block. uses pywin32 library to wrap python code into a legitimate Windows Service. 
Main advantages:
1. Will start automatically the second the PC boots up, before anyoone even logs in.
2. operates with Nt AUTHORITY\SYSTEM preivileges. A stanadard user wont be able to simple open task manager and click "End Task" on it. Will act as the master loop, waking up every few seconds, calling sensors to get data, handling the datae to the network client, and then going back to sleep.
```

## monitoring_core.py
```
System-level extraction.
no network logic.
will use ctypes library to interact with native windows APU (user32.dll, kernel32.dll etc).
Acts as a toolbox of functions that the watchdog can call whenever it needs to check the system state.
```

## network_client.py
```
will take the raw, low-level data gathered by monitoring_core.py and will package in JSON format.
will use requests library to securely POST that data over the Wi-Fi to FastAPI server. 
At the same time, can fire a GET request to see if Admin clicked any "kill process" buttons on react dashboard, adn will pass those commands back to Watchdog.
```

## notifier_ui.py
```
we will use tkinter library for this.
as we have decided we will show the app along with servcie to the employee too, when he will open this app he will just see a pop up made from this. or we can shift to react here as well ( i think it wont suit though) but we will see after discussion.

```

## requirements.txt
```
just to ensure the endpoints have exact same libraries required to execute pyton files.
```


```
Have to seacrh in detail how we will actually test the scripts.
bcs i think we will need to work on compiling way before we finsish the project, we may need to compile even 2 3 files for testing, gotta see that too.
```

```
Snapshot:
1. Take teh picture: kernel32.dll will be used to take snapshot of entire system's memory at the exact millisecond.

2. The iterator: C-structure (PROCESSSENTRY32)
3. The loop: fun called Process32First to look at first item in snapshot, while loop with Process32Next to walk through every single running .exe one by one, extracting name and PID
```
