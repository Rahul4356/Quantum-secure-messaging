import base64
import json
import hashlib
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.backends import default_backend
from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes

class SimpleCrypto:
    def __init__(self):
        self.DS_INNER = b"QUANTUM_MSG_INNER_v1"
        self.DS_OUTER = b"QUANTUM_MSG_OUTER_v1"
    
    def generate_user_keys(self):
        """Generate classical key pairs (we'll add quantum-safe later)"""
        keys = {}
        
        # Classical ECDH keys
        ecdh_private = ec.generate_private_key(ec.SECP384R1(), default_backend())
        ecdh_public = ecdh_private.public_key()
        
        keys['ecdh_private'] = self._serialize_ec_private(ecdh_private)
        keys['ecdh_public'] = self._serialize_ec_public(ecdh_public)
        
        # Classical ECDSA keys
        ecdsa_private = ec.generate_private_key(ec.SECP384R1(), default_backend())
        ecdsa_public = ecdsa_private.public_key()
        
        keys['ecdsa_private'] = self._serialize_ec_private(ecdsa_private)
        keys['ecdsa_public'] = self._serialize_ec_public(ecdsa_public)
        
        # Placeholder for quantum keys (empty for now)
        keys['kyber_private'] = ""
        keys['kyber_public'] = ""
        keys['falcon_private'] = ""
        keys['falcon_public'] = ""
        
        return keys
    
    def perform_key_exchange(self, user1_keys, user2_keys):
        """Simple ECDH key exchange"""
        user1_ecdh_private = self._deserialize_ec_private(user1_keys['ecdh_private'])
        user2_ecdh_public = self._deserialize_ec_public(user2_keys['ecdh_public'])
        
        classical_shared = user1_ecdh_private.exchange(ec.ECDH(), user2_ecdh_public)
        
        # Use HKDF to derive session key
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=b'quantum-messaging-session',
            backend=default_backend()
        )
        
        session_key = hkdf.derive(classical_shared)
        return base64.b64encode(session_key).decode()
    
    def encrypt_message(self, session_key_b64, message):
        """Encrypt with AES-GCM"""
        session_key = base64.b64decode(session_key_b64)
        nonce = get_random_bytes(12)
        
        cipher = AES.new(session_key, AES.MODE_GCM, nonce=nonce)
        ciphertext = cipher.encrypt(message.encode())
        auth_tag = cipher.digest()
        
        return {
            'ciphertext': base64.b64encode(ciphertext).decode(),
            'nonce': base64.b64encode(nonce).decode(),
            'auth_tag': base64.b64encode(auth_tag).decode()
        }
    
    def decrypt_message(self, session_key_b64, encrypted_data):
        """Decrypt AES-GCM message"""
        session_key = base64.b64decode(session_key_b64)
        ciphertext = base64.b64decode(encrypted_data['ciphertext'])
        nonce = base64.b64decode(encrypted_data['nonce'])
        auth_tag = base64.b64decode(encrypted_data['auth_tag'])
        
        cipher = AES.new(session_key, AES.MODE_GCM, nonce=nonce)
        plaintext = cipher.decrypt_and_verify(ciphertext, auth_tag)
        
        return plaintext.decode()
    
    def sign_message(self, user_keys, message):
        """Simple ECDSA signature (we'll add quantum-safe wrapping later)"""
        message_bytes = message.encode()
        message_hash = hashlib.sha256(message_bytes).digest()
        
        ecdsa_private = self._deserialize_ec_private(user_keys['ecdsa_private'])
        ecdsa_sig = ecdsa_private.sign(message_hash, ec.ECDSA(hashes.SHA256()))
        
        return {
            'falcon_sig': "",  # Placeholder
            'ecdsa_sig': base64.b64encode(ecdsa_sig).decode(),
            'algorithm': 'SIMPLE_ECDSA_v1'
        }
    
    def verify_signature(self, user_keys, message, signature_data):
        """Verify ECDSA signature"""
        message_bytes = message.encode()
        message_hash = hashlib.sha256(message_bytes).digest()
        ecdsa_sig = base64.b64decode(signature_data['ecdsa_sig'])
        
        try:
            ecdsa_public = self._deserialize_ec_public(user_keys['ecdsa_public'])
            ecdsa_public.verify(ecdsa_sig, message_hash, ec.ECDSA(hashes.SHA256()))
            return True
        except Exception:
            return False
    
    def _serialize_ec_private(self, key):
        pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption()
        )
        return base64.b64encode(pem).decode()
    
    def _serialize_ec_public(self, key):
        pem = key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo
        )
        return base64.b64encode(pem).decode()
    
    def _deserialize_ec_private(self, key_b64):
        pem = base64.b64decode(key_b64)
        return serialization.load_pem_private_key(pem, password=None, backend=default_backend())
    
    def _deserialize_ec_public(self, key_b64):
        pem = base64.b64decode(key_b64)
        return serialization.load_pem_public_key(pem, backend=default_backend())