"""
crypto_vault.py - The Secure Enclave

Handles Hardware Fingerprinting and TPM Integration for the Zero-Trust Architecture.
"""

import subprocess
import hashlib
import hmac
import base64
import json

class HardwareFingerprinter:
    def __init__(self):
        pass

    def _run_wmic(self, command: str) -> str:
        """
        Executes a silent WMIC command via subprocess and cleans the output.
        Returns the first valid data row, stripping headers and whitespace.
        """
        try:
            # We use CREATE_NO_WINDOW to ensure no console flashes during execution
            creation_flags = 0
            if hasattr(subprocess, 'CREATE_NO_WINDOW'):
                creation_flags = subprocess.CREATE_NO_WINDOW
            elif hasattr(subprocess, 'DETACHED_PROCESS'):
                creation_flags = 0x00000008
            else:
                creation_flags = 0x08000000 # Fallback for Windows CREATE_NO_WINDOW constant

            output = subprocess.check_output(
                command, 
                shell=True, 
                text=True, 
                creationflags=creation_flags
            )
            # WMIC output usually has a header row, empty lines, and then the data.
            lines = [line.strip() for line in output.split('\n') if line.strip()]
            if len(lines) > 1:
                return lines[1]
            return "UNKNOWN"
        except Exception:
            return "UNKNOWN"

    # def get_hashes(self) -> dict:
    #     """
    #     Fetches motherboard, CPU, and SSD serials, and returns the 3/2 hardware hashes.
    #     """
    #     mb_serial = self._run_wmic("wmic baseboard get serialnumber")
    #     cpu_id = self._run_wmic("wmic cpu get processorid")
    #     ssd_serial = self._run_wmic("wmic diskdrive get serialnumber")

    #     hash_mb_cpu = hashlib.sha256(f"{mb_serial}_{cpu_id}".encode('utf-8')).hexdigest()
    #     hash_mb_ssd = hashlib.sha256(f"{mb_serial}_{ssd_serial}".encode('utf-8')).hexdigest()
    #     hash_cpu_ssd = hashlib.sha256(f"{cpu_id}_{ssd_serial}".encode('utf-8')).hexdigest()

    #     return {
    #         "hash_mb_cpu": hash_mb_cpu,
    #         "hash_mb_ssd": hash_mb_ssd,
    #         "hash_cpu_ssd": hash_cpu_ssd
    #     }


def get_hashes(self) -> dict:
        """
        Fetches motherboard, CPU, and SSD serials, hashes them individually,
        and returns them so the server can evaluate a 2-out-of-3 match.
        """
        mb_serial = self._run_wmic("wmic baseboard get serialnumber")
        cpu_id = self._run_wmic("wmic cpu get processorid")
        ssd_serial = self._run_wmic("wmic diskdrive get serialnumber")

        # Hash individually so a single hardware swap only breaks ONE hash
        hash_mb = hashlib.sha256(mb_serial.encode('utf-8')).hexdigest()
        hash_cpu = hashlib.sha256(cpu_id.encode('utf-8')).hexdigest()
        hash_ssd = hashlib.sha256(ssd_serial.encode('utf-8')).hexdigest()

        return {
            "hash_mb": hash_mb,
            "hash_cpu": hash_cpu,
            "hash_ssd": hash_ssd
        }

class TPMController:
    """
    TPM Controller for the Secure Enclave.
    
    [SIMULATED TPM FOR DEVELOPMENT]
    Full implementation of the Windows CNG API (ncrypt.dll) via pure Python ctypes 
    requires defining dozens of C-structures (NCRYPT_PROV_HANDLE, BCRYPT_PKCS1_PADDING_INFO), 
    constants (NCRYPT_MACHINE_KEY_FLAG), and function prototypes (NCryptOpenStorageProvider, 
    NCryptCreatePersistedKey, NCryptFinalizeKey, NCryptSignHash). 
    
    To maintain the "No Bloatware" rule and avoid a massive ctypes wrapper, this class 
    simulates TPM behavior using standard library HMAC-SHA256 as a fallback.
    """
    
    def __init__(self):
        # A simulated hardware-bound secret that cannot be extracted
        self._simulated_tpm_secret = b"SIMULATED_TPM_HARDWARE_BOUND_SECRET_KEY_12345"
        self._simulated_public_key = "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAsimulatedTPMpublicKey001"

    def generate_keys(self) -> str:
        """
        Simulates opening the "Microsoft Platform Crypto Provider", generating 
        an RSA key pair inside the TPM, and returning the exported Public Key.
        
        Returns:
            The exported Public Key as a Base64 string.
        """
        return base64.b64encode(self._simulated_public_key.encode('utf-8')).decode('utf-8')

    def sign_payload(self, payload: str) -> str:
        """
        Simulates NCryptSignHash by hashing the payload and signing it using 
        the TPM's simulated private key.
        
        Args:
            payload (str): The JSON string to sign.
            
        Returns:
            str: The signature as a hex string.
        """
        # In CNG, NCryptSignHash typically expects the pre-computed hash of the payload
        payload_hash = hashlib.sha256(payload.encode('utf-8')).digest()
        
        # Simulate the TPM signing the hash (using HMAC for simulation)
        signature = hmac.new(self._simulated_tpm_secret, payload_hash, hashlib.sha256).hexdigest()
        
        return signature

if __name__ == "__main__":
    import pprint
    
    # ───────────────────────────────────────────────
    # TEST 1: Hardware Fingerprinter
    # ───────────────────────────────────────────────
    print("=" * 60)
    print("TEST 1: Hardware Fingerprinting (3/2 Hashes)")
    print("=" * 60)
    fingerprinter = HardwareFingerprinter()
    hashes = fingerprinter.get_hashes()
    pprint.pprint(hashes)
    
    # ───────────────────────────────────────────────
    # TEST 2: TPM Controller Simulation
    # ───────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("TEST 2: TPM Controller Simulation")
    print("=" * 60)
    tpm = TPMController()
    pub_key = tpm.generate_keys()
    print(f"Exported Public Key (Base64): {pub_key}\n")
    
    test_payload = json.dumps({"action": "telemetry", "data": "test"})
    print(f"Signing Payload: {test_payload}")
    signature = tpm.sign_payload(test_payload)
    print(f"Signature (Hex): {signature}")
