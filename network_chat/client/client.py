"""
Main client implementation for the chat application.
Handles connection to server, message sending/receiving, and GUI updates.
"""

import socket
import threading
import logging
import time
import json
from typing import Optional, Dict, Set, Callable, Tuple, List
from queue import Queue
import select

from ..common.message import Message, MessageType, MessageFactory
from ..common.utils import (
    setup_logging, send_message, receive_message, validate_username,
    send_udp_message, receive_udp_message, UDPReliabilityManager
)
from ..common.encryption import channel_manager, encryption_manager
from .gui import ChatGUI


class ChatClient:
    """
    Main client class that handles server connection and message processing.
    """
    
    def __init__(self, host: str = 'localhost', port: int = 8000, udp_port: int = 8001):
        """
        Initialize the chat client.
        
        Args:
            host: Server host address
            port: Server TCP port number
            udp_port: Server UDP port number
        """
        self.logger = setup_logging("ChatClient")
        self.host = host
        self.port = port
        self.udp_port = udp_port
        
        # Client state
        self.socket: Optional[socket.socket] = None
        self.udp_socket: Optional[socket.socket] = None
        self.username: Optional[str] = None
        self.connected = False
        self.message_queue = Queue()
        self.topology: Dict[str, Set[str]] = {}
        self.last_topology_update = 0  # Track last topology update time
        
        # Channel state
        self.current_channel: Optional[str] = None
        self.user_channels: Dict[str, Dict] = {}  # channel_id -> channel_info
        self.channel_messages: Dict[str, List[Message]] = {}  # channel_id -> messages
        
        # Encryption state
        self.private_key_pem: Optional[bytes] = None
        self.public_key_pem: Optional[bytes] = None
        
        # UDP reliability manager
        self.udp_reliability = UDPReliabilityManager()
        
        # Callbacks
        self.message_callbacks: Set[Callable[[Message], None]] = set()
        self.status_callbacks: Set[Callable[[str], None]] = set()
        self.topology_callbacks: Set[Callable[[Dict[str, Set[str]]], None]] = set()
        self.typing_callbacks: Set[Callable[[str, bool], None]] = set()
        self.channel_callbacks: Set[Callable[[str, Dict], None]] = set()
        self.channel_message_callbacks: Set[Callable[[str, Message], None]] = set()
        
        # Create GUI
        self.gui = ChatGUI(self)
        
        # Start periodic topology updates
        self._start_periodic_updates()
    
    def connect(self, username: str) -> bool:
        """
        Connect to the chat server.
        
        Args:
            username: Username to use for connection
        
        Returns:
            True if connection was successful, False otherwise
        """
        try:
            # Validate username
            is_valid, error_msg = validate_username(username)
            if not is_valid:
                self.logger.error(f"Invalid username: {error_msg}")
                return False
            
            # Create TCP socket and connect
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((self.host, self.port))
            
            # Create UDP socket
            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.bind(('', 0))  # Bind to any available port
            
            # Generate encryption keys
            self._generate_encryption_keys()
            
            # Send connection request
            connect_msg = MessageFactory.create_connect(username)
            if not send_message(self.socket, connect_msg):
                self.logger.error("Failed to send connection request")
                return False
            
            # Wait for connection acknowledgment
            response = receive_message(self.socket)
            if not response or response.msg_type != MessageType.CONNECT_ACK:
                self.logger.error("Failed to receive connection acknowledgment")
                return False
            
            # Store username and mark as connected
            self.username = username
            self.connected = True
            
            # Send public key to server
            if self.public_key_pem:
                key_msg = MessageFactory.create_key_exchange(username, self.public_key_pem.decode())
                self.message_queue.put(key_msg)
            
            # Start message handling threads
            self._start_message_threads()
            
            self.logger.info(f"Successfully connected as {username}")
            return True
        
        except Exception as e:
            self.logger.error(f"Connection failed: {e}")
            return False
    
    def _generate_encryption_keys(self):
        """Generate RSA keypair for encryption."""
        try:
            self.private_key_pem, self.public_key_pem = encryption_manager.generate_keypair()
            self.logger.info("Generated encryption keypair")
        except Exception as e:
            self.logger.error(f"Failed to generate encryption keys: {e}")
    
    def disconnect(self):
        """Disconnect from the chat server."""
            try:
            if self.connected and self.username:
                # Send disconnect message
                    disconnect_msg = MessageFactory.create_disconnect(self.username)
                if self.socket:
                    send_message(self.socket, disconnect_msg)
        
        self.connected = False
            
            # Close sockets
        if self.socket:
                self.socket.close()
            self.socket = None
        
        if self.udp_socket:
                self.udp_socket.close()
            self.udp_socket = None
        
        # Clean up UDP reliability manager
        self.udp_reliability.cleanup()
        
            self.logger.info("Disconnected from server")
        
        except Exception as e:
            self.logger.error(f"Error during disconnect: {e}")
    
    def send_message(self, content: str) -> bool:
        """
        Send a chat message to the server.
        
        Args:
            content: Message content to send
        
        Returns:
            True if message was sent successfully, False otherwise
        """
        if not self.connected or not self.username or not self.socket:
            return False
        
        try:
            if self.current_channel:
                # Send to current channel
                message = MessageFactory.create_channel_message(self.username, content, self.current_channel)
            else:
                # Send to general chat
            message = MessageFactory.create_chat(self.username, content)
            
            self.message_queue.put(message)
            return True
        
        except Exception as e:
            self.logger.error(f"Error sending message: {e}")
            return False
    
    def create_channel(self, name: str, is_encrypted: bool = True, 
                      is_private: bool = False, password: Optional[str] = None) -> bool:
        """
        Create a new channel.
        
        Args:
            name: Channel name
            is_encrypted: Whether channel should be encrypted
            is_private: Whether channel is private
            password: Optional password for channel
        
        Returns:
            True if channel creation was successful, False otherwise
        """
        if not self.connected or not self.username:
            return False
        
        try:
            message = MessageFactory.create_channel_create(
                self.username, name, is_encrypted, is_private, password
            )
            self.message_queue.put(message)
            return True
        
        except Exception as e:
            self.logger.error(f"Error creating channel: {e}")
            return False
    
    def join_channel(self, channel_id: str, password: Optional[str] = None) -> bool:
        """
        Join a channel.
        
        Args:
            channel_id: Channel ID to join
            password: Optional password for channel
        
        Returns:
            True if join was successful, False otherwise
        """
        if not self.connected or not self.username:
            return False
        
        try:
            message = MessageFactory.create_channel_join(self.username, channel_id, password)
            self.message_queue.put(message)
            return True
        
        except Exception as e:
            self.logger.error(f"Error joining channel: {e}")
            return False
    
    def leave_channel(self, channel_id: str) -> bool:
        """
        Leave a channel.
        
        Args:
            channel_id: Channel ID to leave
        
        Returns:
            True if leave was successful, False otherwise
        """
        if not self.connected or not self.username:
            return False
        
        try:
            message = MessageFactory.create_channel_leave(self.username, channel_id)
            self.message_queue.put(message)
            
            # Remove from local state
            if channel_id in self.user_channels:
                del self.user_channels[channel_id]
            if channel_id in self.channel_messages:
                del self.channel_messages[channel_id]
            
            # If leaving current channel, switch to general
            if self.current_channel == channel_id:
                self.current_channel = None
            
            return True
        
        except Exception as e:
            self.logger.error(f"Error leaving channel: {e}")
            return False
    
    def switch_channel(self, channel_id: Optional[str]):
        """
        Switch to a different channel.
        
        Args:
            channel_id: Channel ID to switch to (None for general chat)
        """
        self.current_channel = channel_id
        self.logger.info(f"Switched to channel: {channel_id}")
    
    def get_user_channels(self) -> List[Dict]:
        """Get list of user's channels."""
        return list(self.user_channels.values())
    
    def get_channel_messages(self, channel_id: str) -> List[Message]:
        """Get messages for a specific channel."""
        return self.channel_messages.get(channel_id, [])
    
    def update_status(self, status: str) -> bool:
        """
        Update user status.
        
        Args:
            status: New status message
        
        Returns:
            True if status was updated successfully, False otherwise
        """
        if not self.connected or not self.username:
            return False
        
        try:
            # Send via TCP for reliability
            if self.socket:
                message = MessageFactory.create_status(self.username, status)
                self.message_queue.put(message)
            
            # Also send via UDP for faster updates
            if self.udp_socket:
                udp_msg = MessageFactory.create_udp_status(
                    self.username, status, self.udp_reliability.get_next_seq_num()
                )
                self._send_udp_message(udp_msg)
            
            return True
        
        except Exception as e:
            self.logger.error(f"Error updating status: {e}")
            return False
    
    def send_typing_indicator(self, is_typing: bool) -> bool:
        """
        Send typing indicator via UDP.
        
        Args:
            is_typing: Whether user is typing
        
        Returns:
            True if indicator was sent successfully, False otherwise
        """
        if not self.connected or not self.username:
            return False
        
        try:
            udp_msg = MessageFactory.create_udp_typing(
                self.username, is_typing, self.udp_reliability.get_next_seq_num()
            )
            return self._send_udp_message(udp_msg)
        
        except Exception as e:
            self.logger.error(f"Error sending typing indicator: {e}")
            return False
    
    def _send_udp_message(self, message: Message) -> bool:
        """Send a UDP message to the server."""
        if not self.udp_socket:
            return False
        
        try:
            return self.udp_reliability.send_with_reliability(
                self.udp_socket, message, (self.host, self.udp_port)
            )
        except Exception as e:
            self.logger.error(f"Error sending UDP message: {e}")
            return False
    
    def _request_topology(self):
        """Request current network topology from server."""
        if not self.connected or not self.username:
            return
        
        try:
            message = MessageFactory.create_discover(self.username)
            self.message_queue.put(message)
        
        except Exception as e:
            self.logger.error(f"Error requesting topology: {e}")
    
    def _start_periodic_updates(self):
        """Start periodic updates for topology and other data."""
        def periodic_updates():
            while self.connected:
                try:
                    time.sleep(30)  # Update every 30 seconds
                    if self.connected:
                        self._request_topology()
                except Exception as e:
                    self.logger.error(f"Error in periodic updates: {e}")
        
        update_thread = threading.Thread(target=periodic_updates, daemon=True)
        update_thread.start()
    
    def _start_message_threads(self):
        """Start message handling threads."""
        # Start message receiver thread
        receiver_thread = threading.Thread(target=self._message_receiver, daemon=True)
        receiver_thread.start()
        
        # Start message sender thread
        sender_thread = threading.Thread(target=self._message_sender, daemon=True)
        sender_thread.start()
        
        # Start UDP receiver thread
        udp_thread = threading.Thread(target=self._udp_receiver, daemon=True)
        udp_thread.start()
        
        # Start UDP timeout checker thread
        timeout_thread = threading.Thread(target=self._udp_timeout_checker, daemon=True)
        timeout_thread.start()
    
    def _message_receiver(self):
        """Background thread for receiving messages from server."""
        while self.connected and self.socket:
            try:
                message = receive_message(self.socket)
                if not message:
                    break
                
                # Handle different message types
                if message.msg_type == MessageType.CHAT:
                    self._handle_chat_message(message)
                elif message.msg_type == MessageType.STATUS:
                    self._handle_status_message(message)
                elif message.msg_type == MessageType.DISCOVER_RESP:
                    self._handle_topology_message(message)
                elif message.msg_type == MessageType.ERROR:
                    self._handle_error_message(message)
                elif message.msg_type == MessageType.HISTORY:
                    self._handle_chat_message(message)
                # Channel message handlers
                elif message.msg_type == MessageType.CHANNEL_CREATE:
                    self._handle_channel_create(message)
                elif message.msg_type == MessageType.CHANNEL_JOIN:
                    self._handle_channel_join(message)
                elif message.msg_type == MessageType.CHANNEL_LEAVE:
                    self._handle_channel_leave(message)
                elif message.msg_type == MessageType.CHANNEL_MESSAGE:
                    self._handle_channel_message(message)
                elif message.msg_type == MessageType.CHANNEL_LIST:
                    self._handle_channel_list(message)
                elif message.msg_type == MessageType.CHANNEL_INFO:
                    self._handle_channel_info(message)
                elif message.msg_type == MessageType.CHANNEL_MEMBERS:
                    self._handle_channel_members(message)
                # Security message handlers
                elif message.msg_type == MessageType.KEY_EXCHANGE:
                    self._handle_key_exchange(message)
                elif message.msg_type == MessageType.KEY_REQUEST:
                    self._handle_key_request(message)
                elif message.msg_type == MessageType.KEY_RESPONSE:
                    self._handle_key_response(message)
            
            except Exception as e:
                if self.connected:  # Only log if we're still connected
                    self.logger.error(f"Error receiving message: {e}")
                break
        
        # Connection lost
        self.disconnect()
    
    def _udp_receiver(self):
        """Background thread for receiving UDP messages."""
        while self.connected and self.udp_socket:
            try:
                # Use select to check if there's data to read
                ready, _, _ = select.select([self.udp_socket], [], [], 0.1)
                
                if ready:
                    message, address = receive_udp_message(self.udp_socket)
                    if not message or not address:
                        continue
                    
                    # Handle different UDP message types
                    if message.msg_type == MessageType.UDP_TOPOLOGY:
                        self._handle_udp_topology(message)
                    elif message.msg_type == MessageType.UDP_STATUS:
                        self._handle_udp_status(message)
                    elif message.msg_type == MessageType.UDP_TYPING:
                        self._handle_udp_typing(message)
                    elif message.msg_type == MessageType.UDP_ACK:
                        self._handle_udp_ack(message)
            
            except Exception as e:
                if self.connected:
                    self.logger.error(f"Error receiving UDP message: {e}")
                time.sleep(0.1)
    
    def _udp_timeout_checker(self):
        """Background thread for checking UDP timeouts."""
        while self.connected and self.udp_socket:
            try:
                # Check for timeouts and retransmit if needed
                pending_count = len(self.udp_reliability.pending_messages)
                if pending_count > 0:
                    self.logger.debug(f"Checking {pending_count} pending UDP messages for timeouts")
                self.udp_reliability.check_timeouts(self.udp_socket)
                
                time.sleep(1)  # Check every second
                
            except Exception as e:
                if self.connected:
                    self.logger.error(f"Error in UDP timeout checker: {e}")
                time.sleep(1)
    
    def _handle_udp_topology(self, message: Message):
        """Handle UDP topology update message."""
        try:
            # Send ACK
            if self.udp_socket:
                ack_msg = message.create_udp_ack()
                send_udp_message(self.udp_socket, ack_msg, (self.host, self.udp_port))
            
            # Parse topology data
            topology_data = json.loads(message.content)
            self.topology = topology_data
            self.last_topology_update = time.time()
            
            # Notify callbacks
            for callback in self.topology_callbacks:
                try:
                    callback(self.topology)
                except Exception as e:
                    self.logger.error(f"Error in topology callback: {e}")
            
        except Exception as e:
            self.logger.error(f"Error handling UDP topology: {e}")
    
    def _handle_udp_status(self, message: Message):
        """Handle UDP status update message."""
        try:
            # Send ACK
            if self.udp_socket:
                ack_msg = message.create_udp_ack()
                send_udp_message(self.udp_socket, ack_msg, (self.host, self.udp_port))
            
            # Notify callbacks
            for callback in self.status_callbacks:
                try:
                    callback(f"{message.sender}: {message.content}")
                except Exception as e:
                    self.logger.error(f"Error in status callback: {e}")
            
        except Exception as e:
            self.logger.error(f"Error handling UDP status: {e}")
    
    def _handle_udp_typing(self, message: Message):
        """Handle UDP typing indicator message."""
        try:
            # Send ACK
            if self.udp_socket:
                ack_msg = message.create_udp_ack()
                send_udp_message(self.udp_socket, ack_msg, (self.host, self.udp_port))
            
            # Parse typing data
            typing_data = json.loads(message.content)
            is_typing = typing_data.get("typing", False)
            
            # Notify callbacks
            for callback in self.typing_callbacks:
                try:
                    callback(message.sender, is_typing)
                except Exception as e:
                    self.logger.error(f"Error in typing callback: {e}")
            
        except Exception as e:
            self.logger.error(f"Error handling UDP typing: {e}")
    
    def _handle_udp_ack(self, message: Message):
        """Handle UDP acknowledgment message."""
        try:
            # Process the ACK in reliability manager
            self.udp_reliability.handle_ack(message)
        except Exception as e:
            self.logger.error(f"Error handling UDP ACK: {e}")
    
    def _message_sender(self):
        """Background thread for sending messages to server."""
        while self.connected and self.socket:
            try:
                # Get message from queue
                message = self.message_queue.get()
                
                # Send message
                if not send_message(self.socket, message):
                    self.logger.error("Failed to send message")
                
                self.message_queue.task_done()
                
            except Exception as e:
                if self.connected:  # Only log if we're still connected
                    self.logger.error(f"Error sending message: {e}")
                time.sleep(0.1)  # Prevent busy waiting
    
    def _handle_chat_message(self, message: Message):
        """Handle incoming chat message."""
        for callback in self.message_callbacks:
            try:
                callback(message)
            except Exception as e:
                self.logger.error(f"Error in message callback: {e}")
    
    def _handle_status_message(self, message: Message):
        """Handle status update message."""
        try:
            # Parse status message
            status = message.content.lower()
            
            # Update local topology if needed
            if message.sender in self.topology:
                # Update user status in topology
                pass  # Topology updates handled separately
            
            # Notify callbacks
            for callback in self.status_callbacks:
                try:
                    callback(f"{message.sender}: {message.content}")
                except Exception as e:
                    self.logger.error(f"Error in status callback: {e}")
        
        except Exception as e:
            self.logger.error(f"Error handling status message: {e}")
    
    def _handle_topology_message(self, message: Message):
        """Handle topology update message."""
        try:
            # Parse topology data
            topology_data = json.loads(message.content)
            self.topology = topology_data
            self.last_topology_update = time.time()
            
            # Notify callbacks
            for callback in self.topology_callbacks:
                try:
                    callback(self.topology)
                except Exception as e:
                    self.logger.error(f"Error in topology callback: {e}")
        
        except Exception as e:
            self.logger.error(f"Error handling topology message: {e}")
    
    def _handle_error_message(self, message: Message):
        """Handle error message."""
        self.logger.error(f"Server error: {message.content}")
    
    # Channel message handlers
    def _handle_channel_create(self, message: Message):
        """Handle channel creation response."""
        try:
            channel_info = json.loads(message.content)
            channel_id = channel_info['id']
            
            # Add to user channels
            self.user_channels[channel_id] = channel_info
            
            # Notify callbacks
            for callback in self.channel_callbacks:
                try:
                    callback(channel_id, channel_info)
                except Exception as e:
                    self.logger.error(f"Error in channel callback: {e}")
            
            self.logger.info(f"Created channel: {channel_info['name']}")
            
        except Exception as e:
            self.logger.error(f"Error handling channel create: {e}")
    
    def _handle_channel_join(self, message: Message):
        """Handle channel join response."""
        try:
            channel_info = json.loads(message.content)
            channel_id = channel_info['id']
            
            # Add to user channels
            self.user_channels[channel_id] = channel_info
            
            # Initialize channel messages
            if channel_id not in self.channel_messages:
                self.channel_messages[channel_id] = []
            
            # Notify callbacks
            for callback in self.channel_callbacks:
                try:
                    callback(channel_id, channel_info)
                except Exception as e:
                    self.logger.error(f"Error in channel callback: {e}")
            
            self.logger.info(f"Joined channel: {channel_info['name']}")
            
        except Exception as e:
            self.logger.error(f"Error handling channel join: {e}")
    
    def _handle_channel_leave(self, message: Message):
        """Handle channel leave response."""
        try:
            channel_id = message.content
            
            # Remove from user channels
            if channel_id in self.user_channels:
                del self.user_channels[channel_id]
            
            # Remove channel messages
            if channel_id in self.channel_messages:
                del self.channel_messages[channel_id]
            
            # If leaving current channel, switch to general
            if self.current_channel == channel_id:
                self.current_channel = None
            
            self.logger.info(f"Left channel: {channel_id}")
            
        except Exception as e:
            self.logger.error(f"Error handling channel leave: {e}")
    
    def _handle_channel_message(self, message: Message):
        """Handle channel message."""
        try:
            channel_id = message.channel_id
            if not channel_id:
                return
            
            # Decrypt message if needed
            if channel_manager.is_channel_encrypted(channel_id):
                try:
                    decrypted_content = channel_manager.decrypt_channel_message(message.content, channel_id)
                    message.content = decrypted_content
                except Exception as e:
                    self.logger.error(f"Failed to decrypt channel message: {e}")
                    message.content = "[Encrypted message - decryption failed]"
            
            # Store in channel messages
            if channel_id not in self.channel_messages:
                self.channel_messages[channel_id] = []
            self.channel_messages[channel_id].append(message)
            
            # Notify callbacks
            for callback in self.channel_message_callbacks:
                try:
                    callback(channel_id, message)
                except Exception as e:
                    self.logger.error(f"Error in channel message callback: {e}")
            
        except Exception as e:
            self.logger.error(f"Error handling channel message: {e}")
    
    def _handle_channel_list(self, message: Message):
        """Handle channel list message."""
        try:
            channels = json.loads(message.content)
            
            # Update user channels
            self.user_channels.clear()
            for channel_info in channels:
                channel_id = channel_info['id']
                self.user_channels[channel_id] = channel_info
                
                # Initialize channel messages if not exists
                if channel_id not in self.channel_messages:
                    self.channel_messages[channel_id] = []
            
            self.logger.info(f"Received channel list: {len(channels)} channels")
            
        except Exception as e:
            self.logger.error(f"Error handling channel list: {e}")
    
    def _handle_channel_info(self, message: Message):
        """Handle channel info message."""
        try:
            channel_info = json.loads(message.content)
            channel_id = channel_info['id']
            
            # Update channel info
            self.user_channels[channel_id] = channel_info
            
            # Notify callbacks
            for callback in self.channel_callbacks:
                try:
                    callback(channel_id, channel_info)
                except Exception as e:
                    self.logger.error(f"Error in channel callback: {e}")
            
        except Exception as e:
            self.logger.error(f"Error handling channel info: {e}")
    
    def _handle_channel_members(self, message: Message):
        """Handle channel members message."""
        try:
            members = json.loads(message.content)
            channel_id = message.channel_id
            
            # Update channel info with members
            if channel_id in self.user_channels:
                self.user_channels[channel_id]['members'] = members
            
            self.logger.info(f"Channel {channel_id} has {len(members)} members")
            
        except Exception as e:
            self.logger.error(f"Error handling channel members: {e}")
    
    # Security message handlers
    def _handle_key_exchange(self, message: Message):
        """Handle key exchange message."""
        try:
            username = message.sender
            public_key = message.content
            
            # Store peer's public key
            encryption_manager.add_peer_public_key(username, public_key.encode())
            self.logger.info(f"Stored public key for {username}")
            
        except Exception as e:
            self.logger.error(f"Error handling key exchange: {e}")
    
    def _handle_key_request(self, message: Message):
        """Handle key request message."""
        try:
            channel_id = message.content
            
            # Request key from server
            if self.username:  # Check if username is not None
                key_request = MessageFactory.create_key_request(self.username, channel_id)
                self.message_queue.put(key_request)
            
        except Exception as e:
            self.logger.error(f"Error handling key request: {e}")
    
    def _handle_key_response(self, message: Message):
        """Handle key response message."""
        try:
            channel_id = message.channel_id
            encrypted_key = message.content
            
            # Decrypt channel key with our private key
            if self.private_key_pem and channel_id:  # Check if both are not None
                try:
                    decrypted_key = encryption_manager.decrypt_with_private_key(encrypted_key.encode())
                    encryption_manager.channel_keys[channel_id] = decrypted_key
                    self.logger.info(f"Received and decrypted key for channel {channel_id}")
                except Exception as e:
                    self.logger.error(f"Failed to decrypt channel key: {e}")
            
        except Exception as e:
            self.logger.error(f"Error handling key response: {e}")
    
    # Callback registration methods
    def register_message_callback(self, callback: Callable[[Message], None]):
        """Register a callback for chat messages."""
        self.message_callbacks.add(callback)
    
    def register_status_callback(self, callback: Callable[[str], None]):
        """Register a callback for status updates."""
        self.status_callbacks.add(callback)
    
    def register_topology_callback(self, callback: Callable[[Dict[str, Set[str]]], None]):
        """Register a callback for topology updates."""
        self.topology_callbacks.add(callback)
    
    def register_typing_callback(self, callback: Callable[[str, bool], None]):
        """Register a callback for typing indicators."""
        self.typing_callbacks.add(callback)
    
    def register_channel_callback(self, callback: Callable[[str, Dict], None]):
        """Register a callback for channel updates."""
        self.channel_callbacks.add(callback)
    
    def register_channel_message_callback(self, callback: Callable[[str, Message], None]):
        """Register a callback for channel messages."""
        self.channel_message_callbacks.add(callback)
    
    def start(self):
        """Start the client GUI."""
        self.gui.start()
    
    def stop(self):
        """Stop the client and clean up."""
        self.disconnect()
        if self.gui:
            self.gui.stop()


def main():
    """Main entry point for the client."""
    try:
        client = ChatClient()
        client.gui.start()
    except KeyboardInterrupt:
        print("\nShutting down client...")
    except Exception as e:
        print(f"Client error: {e}")
    finally:
        if 'client' in locals():
            client.disconnect()


if __name__ == "__main__":
    main() 