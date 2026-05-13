import socket

BROADCAST_PORT = 9999

def listen_for_server():
    print(f"[*] Radar active. Listening for UDP broadcasts on port {BROADCAST_PORT}...")
    
    # Set up the UDP socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    
    # Bind to all network interfaces on port 9999
    s.bind(('', BROADCAST_PORT))
    
    while True:
        # Wait until a packet is received
        data, addr = s.recvfrom(1024)
        message = data.decode('utf-8')
        
        print(f"[+] INCOMING PACKET FROM {addr[0]}: {message}")

if __name__ == "__main__":
    listen_for_server()