"""
Utility functions for the chat application.
"""

import socket
import logging
import json
import time
import os
from typing import Tuple, Optional, Dict, Any
from .message import Message


def setup_logging(name: str, level: int = logging.INFO) -> logging.Logger:
    """
    Set up logging configuration for the application.
    Logs to both console and a file.
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)
    
    if not logger.handlers:
        # Formatter'ı tanımla
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )

        # Console Handler (Mevcut)
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

        # File Handler (Yeni)
        log_dir = 'logs'
        if not os.path.exists(log_dir):
            os.makedirs(log_dir)
        
        file_handler = logging.FileHandler(os.path.join(log_dir, 'server.log'), mode='w', encoding='utf-8')
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    
    return logger


def get_local_ip() -> str:
    """
    Get the local IP address of the machine.
    
    Returns:
        Local IP address as string
    """
    try:
        # Create a socket to determine the local IP
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        return local_ip
    except Exception:
        return "127.0.0.1"


def find_available_port(start_port: int = 8000, max_attempts: int = 100) -> Optional[int]:
    """
    Find an available port starting from start_port.
    
    Args:
        start_port: Port to start searching from
        max_attempts: Maximum number of ports to try
    
    Returns:
        Available port number or None if no port is available
    """
    for port in range(start_port, start_port + max_attempts):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('', port))
                return port
        except OSError:
            continue
    return None


def find_available_udp_port(start_port: int = 8001, max_attempts: int = 100) -> Optional[int]:
    """
    Find an available UDP port starting from start_port.
    
    Args:
        start_port: Port to start searching from
        max_attempts: Maximum number of ports to try
    
    Returns:
        Available UDP port number or None if no port is available
    """
    for port in range(start_port, start_port + max_attempts):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.bind(('', port))
                return port
        except OSError:
            continue
    return None


def send_message(sock: socket.socket, message: Message) -> bool:
    """
    Send a message over a socket with proper framing.
    
    Args:
        sock: Socket to send the message over
        message: Message to send
    
    Returns:
        True if message was sent successfully, False otherwise
    """
    try:
        # Convert message to JSON and encode
        data = message.to_json().encode('utf-8')
        # Send length of data first (4 bytes)
        length = len(data)
        sock.sendall(length.to_bytes(4, 'big'))
        # Send the actual data
        sock.sendall(data)
        return True
    except Exception as e:
        logging.error(f"Error sending message: {e}")
        return False


def send_udp_message(sock: socket.socket, message: Message, address: Tuple[str, int]) -> bool:
    """
    Send a UDP message to a specific address.
    
    Args:
        sock: UDP socket to send the message over
        message: Message to send
        address: Tuple of (host, port) to send to
    
    Returns:
        True if message was sent successfully, False otherwise
    """
    try:
        # Convert message to JSON and encode
        data = message.to_json().encode('utf-8')
        # Send the data directly (UDP doesn't need framing)
        sock.sendto(data, address)
        return True
    except Exception as e:
        logging.error(f"Error sending UDP message: {e}")
        return False


def receive_message(sock: socket.socket) -> Optional[Message]:
    """
    Receive a message from a socket with proper framing.
    
    Args:
        sock: Socket to receive the message from
    
    Returns:
        Received Message object or None if error occurs
    """
    try:
        # Receive the length of the message (4 bytes)
        length_data = sock.recv(4)
        if not length_data:
            return None
        
        length = int.from_bytes(length_data, 'big')
        
        # Receive the actual message data
        data = b''
        while len(data) < length:
            chunk = sock.recv(min(length - len(data), 4096))
            if not chunk:
                return None
            data += chunk
        
        # Parse the received JSON data into a Message object
        return Message.from_json(data.decode('utf-8'))
    except Exception as e:
        logging.error(f"Error receiving message: {e}")
        return None


def receive_udp_message(sock: socket.socket) -> Tuple[Optional[Message], Optional[Tuple[str, int]]]:
    """
    Receive a UDP message from a socket.
    
    Args:
        sock: UDP socket to receive the message from
    
    Returns:
        Tuple of (Message object, (host, port) address) or (None, None) if error occurs
    """
    try:
        # Receive data and address
        data, address = sock.recvfrom(4096)
        if not data:
            return None, None
        
        # Parse the received JSON data into a Message object
        message = Message.from_json(data.decode('utf-8'))
        return message, address
    except Exception as e:
        logging.error(f"Error receiving UDP message: {e}")
        return None, None


def format_message(message: Message) -> str:
    """
    Format a message for display in the chat interface.
    
    Args:
        message: Message to format
    
    Returns:
        Formatted message string
    """
    if message.msg_type.value == "CHAT":
        return f"[{message.sender}]: {message.content}"
    elif message.msg_type.value == "STATUS":
        return f"*** {message.sender} is {message.content} ***"
    elif message.msg_type.value == "ERROR":
        return f"!!! Error: {message.content} !!!"
    else:
        return f"[{message.msg_type.value}] {message.content}"


def validate_username(username: str) -> Tuple[bool, str]:
    """
    Validate a username.
    
    Args:
        username: Username to validate
    
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not username:
        return False, "Username cannot be empty"
    if len(username) < 3:
        return False, "Username must be at least 3 characters long"
    if len(username) > 20:
        return False, "Username must be at most 20 characters long"
    if not username.isalnum():
        return False, "Username must contain only letters and numbers"
    return True, ""


class UDPReliabilityManager:
    """
    Manages UDP message reliability with sequence numbers, acknowledgments, and retransmission.
    """
    
    def __init__(self, timeout: float = 2.0, max_retries: int = 3):
        """
        Initialize the UDP reliability manager.
        
        Args:
            timeout: Timeout for acknowledgments in seconds
            max_retries: Maximum number of retransmission attempts
        """
        self.timeout = timeout
        self.max_retries = max_retries
        self.pending_messages: Dict[int, Dict[str, Any]] = {}  # seq_num -> message info
        self.next_seq_num = 1
        self.received_acks: set = set()
    
    def get_next_seq_num(self) -> int:
        """Get the next sequence number."""
        seq_num = self.next_seq_num
        self.next_seq_num += 1
        return seq_num
    
    def send_with_reliability(self, sock: socket.socket, message: Message, 
                            address: Tuple[str, int]) -> bool:
        """
        Send a UDP message with reliability guarantees.
        
        Args:
            sock: UDP socket to send the message over
            message: Message to send
            address: Tuple of (host, port) to send to
        
        Returns:
            True if message was sent successfully, False otherwise
        """
        if not message.is_udp:
            return send_udp_message(sock, message, address)
        
        # Assign sequence number if not already set
        if message.seq_num is None:
            message.seq_num = self.get_next_seq_num()
        
        # Store message info for retransmission
        self.pending_messages[message.seq_num] = {
            'message': message,
            'address': address,
            'send_time': time.time(),
            'retries': 0
        }
        
        # Send the message
        return send_udp_message(sock, message, address)
    
    def handle_ack(self, ack_message: Message) -> bool:
        """
        Handle an acknowledgment message.
        
        Args:
            ack_message: Acknowledgment message received
        
        Returns:
            True if ACK was processed successfully, False otherwise
        """
        if not ack_message.is_udp or ack_message.ack_num is None:
            return False
        
        ack_num = ack_message.ack_num
        if ack_num in self.pending_messages:
            # Remove acknowledged message from pending list
            del self.pending_messages[ack_num]
            self.received_acks.add(ack_num)
            return True
        
        return False
    
    def check_timeouts(self, sock: socket.socket) -> None:
        """
        Check for timed out messages and retransmit if necessary.
        
        Args:
            sock: UDP socket to retransmit messages over
        """
        current_time = time.time()
        timed_out_seqs = []
        
        for seq_num, msg_info in self.pending_messages.items():
            if current_time - msg_info['send_time'] > self.timeout:
                if msg_info['retries'] < self.max_retries:
                    # Retransmit the message
                    msg_info['retries'] += 1
                    msg_info['send_time'] = current_time
                    send_udp_message(sock, msg_info['message'], msg_info['address'])
                    logging.info(f"Retransmitting UDP message {seq_num} (attempt {msg_info['retries']})")
                else:
                    # Max retries exceeded, mark as failed
                    timed_out_seqs.append(seq_num)
                    logging.error(f"UDP message {seq_num} failed after {self.max_retries} retries")
        
        # Remove failed messages
        for seq_num in timed_out_seqs:
            del self.pending_messages[seq_num]
    
    def cleanup(self) -> None:
        """Clean up the reliability manager."""
        self.pending_messages.clear()
        self.received_acks.clear() 