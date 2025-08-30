"""
Encryption utilities for secure chat communication.
Provides AES encryption, key management, and secure message handling.
"""

import os
import base64
import hashlib
import time
from typing import Optional, Tuple, Dict
try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa, padding
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.backends import default_backend
    CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
    CRYPTOGRAPHY_AVAILABLE = False
    # Fallback implementations for when cryptography is not available
    class Cipher:
        pass
    class algorithms:
        pass
    class modes:
        pass
    class hashes:
        pass
    class serialization:
        pass
    class rsa:
        pass
    class padding:
        pass
    class PBKDF2HMAC:
        pass
    class default_backend:
        pass

import json
import secrets


class EncryptionManager:
    """Manages encryption keys and provides encryption/decryption methods."""
    
    def __init__(self):
        if not CRYPTOGRAPHY_AVAILABLE:
            raise ImportError("cryptography library is required for encryption features")
        
        self.backend = default_backend()
        self.channel_keys: Dict[str, bytes] = {}  # channel_id -> AES key
        self.private_key: Optional[rsa.RSAPrivateKey] = None
        self.public_key: Optional[rsa.RSAPublicKey] = None
        self.peer_public_keys: Dict[str, rsa.RSAPublicKey] = {}  # username -> public key
        
    def generate_keypair(self) -> Tuple[bytes, bytes]:
        """Generate RSA keypair for secure key exchange."""
        self.private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
            backend=self.backend
        )
        self.public_key = self.private_key.public_key()
        
        # Serialize keys
        private_pem = self.private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption()
        )
        public_pem = self.public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo
        )
        
        return private_pem, public_pem
    
    def load_keypair(self, private_pem: bytes, public_pem: bytes):
        """Load existing RSA keypair."""
        self.private_key = serialization.load_pem_private_key(
            private_pem, password=None, backend=self.backend
        )
        self.public_key = serialization.load_pem_public_key(
            public_pem, backend=self.backend
        )
    
    def add_peer_public_key(self, username: str, public_pem: bytes):
        """Add a peer's public key for secure communication."""
        self.peer_public_keys[username] = serialization.load_pem_public_key(
            public_pem, backend=self.backend
        )
    
    def generate_channel_key(self, channel_id: str) -> bytes:
        """Generate a new AES key for a channel."""
        key = os.urandom(32)  # 256-bit key
        self.channel_keys[channel_id] = key
        return key
    
    def get_channel_key(self, channel_id: str) -> Optional[bytes]:
        """Get the AES key for a channel."""
        return self.channel_keys.get(channel_id)
    
    def encrypt_message(self, message: str, channel_id: str) -> str:
        """Encrypt a message for a specific channel."""
        key = self.get_channel_key(channel_id)
        if not key:
            raise ValueError(f"No key found for channel {channel_id}")
        
        # Generate random IV
        iv = os.urandom(16)
        
        # Create cipher
        cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=self.backend)
        encryptor = cipher.encryptor()
        
        # Pad message to 16-byte boundary
        padded_message = self._pad_message(message.encode('utf-8'))
        
        # Encrypt
        encrypted_data = encryptor.update(padded_message) + encryptor.finalize()
        
        # Combine IV and encrypted data
        combined = iv + encrypted_data
        
        # Return base64 encoded
        return base64.b64encode(combined).decode('utf-8')
    
    def decrypt_message(self, encrypted_message: str, channel_id: str) -> str:
        """Decrypt a message from a specific channel."""
        key = self.get_channel_key(channel_id)
        if not key:
            raise ValueError(f"No key found for channel {channel_id}")
        
        # Decode base64
        combined = base64.b64decode(encrypted_message.encode('utf-8'))
        
        # Extract IV and encrypted data
        iv = combined[:16]
        encrypted_data = combined[16:]
        
        # Create cipher
        cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=self.backend)
        decryptor = cipher.decryptor()
        
        # Decrypt
        padded_message = decryptor.update(encrypted_data) + decryptor.finalize()
        
        # Remove padding
        message = self._unpad_message(padded_message)
        
        return message.decode('utf-8')
    
    def encrypt_with_public_key(self, data: bytes, username: str) -> bytes:
        """Encrypt data with a peer's public key."""
        if username not in self.peer_public_keys:
            raise ValueError(f"No public key found for user {username}")
        
        public_key = self.peer_public_keys[username]
        encrypted = public_key.encrypt(
            data,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None
            )
        )
        return encrypted
    
    def decrypt_with_private_key(self, encrypted_data: bytes) -> bytes:
        """Decrypt data with our private key."""
        if not self.private_key:
            raise ValueError("No private key available")
        
        decrypted = self.private_key.decrypt(
            encrypted_data,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None
            )
        )
        return decrypted
    
    def _pad_message(self, message: bytes) -> bytes:
        """Pad message to 16-byte boundary using PKCS7 padding."""
        block_size = 16
        padding_length = block_size - (len(message) % block_size)
        padding = bytes([padding_length] * padding_length)
        return message + padding
    
    def _unpad_message(self, padded_message: bytes) -> bytes:
        """Remove PKCS7 padding from message."""
        padding_length = padded_message[-1]
        return padded_message[:-padding_length]
    
    def generate_secure_channel_id(self) -> str:
        """Generate a secure random channel ID."""
        return base64.urlsafe_b64encode(os.urandom(16)).decode('utf-8').rstrip('=')


class ChannelManager:
    """Manages chat channels and their security settings."""
    
    def __init__(self):
        self.channels: Dict[str, Dict] = {}  # channel_id -> channel_info
        self.user_channels: Dict[str, set] = {}  # username -> set of channel_ids
        self.encryption_manager = EncryptionManager()
    
    def create_channel(self, name: str, creator: str, is_encrypted: bool = True, 
                      is_private: bool = False, password: Optional[str] = None) -> str:
        """Create a new chat channel."""
        channel_id = self.encryption_manager.generate_secure_channel_id()
        
        channel_info = {
            'id': channel_id,
            'name': name,
            'creator': creator,
            'is_encrypted': is_encrypted,
            'is_private': is_private,
            'password_hash': None,
            'members': {creator},
            'created_at': time.time(),
            'key': None
        }
        
        if is_encrypted:
            channel_info['key'] = self.encryption_manager.generate_channel_key(channel_id)
        
        if password:
            channel_info['password_hash'] = hashlib.sha256(password.encode()).hexdigest()
        
        self.channels[channel_id] = channel_info
        
        # Add creator to channel
        if creator not in self.user_channels:
            self.user_channels[creator] = set()
        self.user_channels[creator].add(channel_id)
        
        return channel_id
    
    def join_channel(self, channel_id: str, username: str, password: Optional[str] = None) -> bool:
        """Join a channel."""
        if channel_id not in self.channels:
            return False
        
        channel = self.channels[channel_id]
        
        # Check if channel is private and user is not creator
        if channel['is_private'] and username != channel['creator']:
            return False
        
        # Check password if required
        if channel['password_hash']:
            if not password:
                return False
            if hashlib.sha256(password.encode()).hexdigest() != channel['password_hash']:
                return False
        
        # Add user to channel
        channel['members'].add(username)
        
        if username not in self.user_channels:
            self.user_channels[username] = set()
        self.user_channels[username].add(channel_id)
        
        return True
    
    def leave_channel(self, channel_id: str, username: str):
        """Leave a channel."""
        if channel_id in self.channels:
            self.channels[channel_id]['members'].discard(username)
        
        if username in self.user_channels:
            self.user_channels[username].discard(channel_id)
    
    def get_user_channels(self, username: str) -> list:
        """Get all channels a user is member of."""
        if username not in self.user_channels:
            return []
        
        channels = []
        for channel_id in self.user_channels[username]:
            if channel_id in self.channels:
                channel_info = self.channels[channel_id].copy()
                # Don't include sensitive info
                channel_info.pop('key', None)
                channel_info.pop('password_hash', None)
                channels.append(channel_info)
        
        return channels
    
    def get_channel_members(self, channel_id: str) -> set:
        """Get all members of a channel."""
        if channel_id not in self.channels:
            return set()
        return self.channels[channel_id]['members'].copy()
    
    def is_channel_encrypted(self, channel_id: str) -> bool:
        """Check if a channel uses encryption."""
        if channel_id not in self.channels:
            return False
        return self.channels[channel_id]['is_encrypted']
    
    def encrypt_channel_message(self, message: str, channel_id: str) -> str:
        """Encrypt a message for a channel."""
        if not self.is_channel_encrypted(channel_id):
            return message
        
        return self.encryption_manager.encrypt_message(message, channel_id)
    
    def decrypt_channel_message(self, encrypted_message: str, channel_id: str) -> str:
        """Decrypt a message from a channel."""
        if not self.is_channel_encrypted(channel_id):
            return encrypted_message
        
        return self.encryption_manager.decrypt_message(encrypted_message, channel_id)


# Global instances
encryption_manager = EncryptionManager()
channel_manager = ChannelManager()


def encrypt_message_for_channel(message: str, channel_id: str) -> str:
    """Convenience function to encrypt a message for a channel."""
    return channel_manager.encrypt_channel_message(message, channel_id)


def decrypt_message_from_channel(encrypted_message: str, channel_id: str) -> str:
    """Convenience function to decrypt a message from a channel."""
    return channel_manager.decrypt_channel_message(encrypted_message, channel_id) 