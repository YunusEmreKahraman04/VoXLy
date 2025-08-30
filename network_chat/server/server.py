"""
Main server implementation for the chat application.
Handles client connections, message routing, and network topology.
"""

import socket
import threading
import logging
import time
from typing import Dict, Set, Optional, List, Tuple
from queue import Queue
import json
from dataclasses import dataclass, field
from enum import Enum
import select

from ..common.message import Message, MessageType, MessageFactory
from ..common.utils import (
    setup_logging, send_message, receive_message, find_available_port,
    find_available_udp_port, send_udp_message, receive_udp_message,
    UDPReliabilityManager
)
from ..common.encryption import channel_manager, encryption_manager


class UserStatus(Enum):
    ONLINE = "online"
    AWAY = "away"
    BUSY = "busy"
    OFFLINE = "offline"


@dataclass
class UserConnection:
    """Represents a connected user."""
    socket: socket.socket
    connections: Set[str] = field(default_factory=set)  # Set of usernames this user is connected to
    avatar_b64: Optional[str] = None       # Avatar image as base64 string
    status: str = "Çevrimiçi"   # Kullanıcı durumu (varsayılan: Çevrimiçi)
    udp_address: Optional[Tuple[str, int]] = None  # UDP address for this user
    public_key: Optional[str] = None       # User's public key for encryption


class ChatServer:
    """
    Main server class that handles client connections and message routing.
    """
    
    def __init__(self, host: str = '0.0.0.0', port: Optional[int] = None, udp_port: Optional[int] = None):
        """
        Initialize the chat server.
        
        Args:
            host: Host address to bind to
            port: Port to listen on (if None, will find available port)
            udp_port: UDP port to listen on (if None, will find available port)
        """
        self.logger = setup_logging("ChatServer")
        self.host = host
        self.port = port or find_available_port()
        self.udp_port = udp_port or find_available_udp_port()
        
        if not self.port:
            raise RuntimeError("Could not find an available TCP port")
        if not self.udp_port:
            raise RuntimeError("Could not find an available UDP port")
        
        # Server state
        self.users: Dict[str, UserConnection] = {}  # username -> UserConnection
        self.client_threads: Dict[str, threading.Thread] = {}  # username -> thread
        self.message_queue = Queue()
        self.running = False
        self.message_history = []  # Mesaj geçmişi
        self.channel_history: Dict[str, List[Message]] = {}  # channel_id -> message history
        
        # UDP reliability manager
        self.udp_reliability = UDPReliabilityManager()
        
        # Create server sockets
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp_socket.setblocking(False)  # Non-blocking mode for UDP
        
        self.logger.info(f"Initializing server on {host}:{self.port} (TCP) and {self.udp_port} (UDP)")
    
    def start(self):
        """Start the chat server."""
        try:
            # Bind TCP socket
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(5)
            
            # Bind UDP socket
            self.udp_socket.bind((self.host, self.udp_port))
            
            self.running = True
            
            # Start message router thread
            router_thread = threading.Thread(target=self._message_router)
            router_thread.daemon = True
            router_thread.start()
            
            # Start UDP handler thread
            udp_thread = threading.Thread(target=self._udp_handler)
            udp_thread.daemon = True
            udp_thread.start()
            
            # Start UDP timeout checker thread
            timeout_thread = threading.Thread(target=self._udp_timeout_checker)
            timeout_thread.daemon = True
            timeout_thread.start()
            
            self.logger.info(f"Server started on {self.host}:{self.port} (TCP) and {self.udp_port} (UDP)")
            
            # Main accept loop
            while self.running:
                try:
                    client_socket, address = self.server_socket.accept()
                    self.logger.info(f"New TCP connection from {address}")
                    
                    # Start client handler thread
                    client_thread = threading.Thread(
                        target=self._handle_client,
                        args=(client_socket, address)
                    )
                    client_thread.daemon = True
                    client_thread.start()
                    
                except Exception as e:
                    if self.running:  # Only log if we're still supposed to be running
                        self.logger.error(f"Error accepting TCP connection: {e}")
        
        except Exception as e:
            self.logger.error(f"Server error: {e}")
            self.stop()
    
    def stop(self):
        """Stop the chat server and clean up resources."""
        self.running = False
        
        # Close all client connections
        for username, user_conn in self.users.items():
            try:
                user_conn.socket.close()
            except:
                pass
        
        # Close server sockets
        try:
            self.server_socket.close()
        except:
            pass
        
        try:
            self.udp_socket.close()
        except:
            pass
        
        # Clean up UDP reliability manager
        self.udp_reliability.cleanup()
        
        self.logger.info("Server stopped")
    
    def _udp_handler(self):
        """Handle UDP messages from clients."""
        while self.running:
            try:
                # Use select to check if there's data to read
                ready, _, _ = select.select([self.udp_socket], [], [], 0.1)
                
                if ready:
                    message, address = receive_udp_message(self.udp_socket)
                    if not message or not address:
                        continue
                    
                    self.logger.info(f"Received UDP message from {address}: {message.msg_type}")
                    
                    # Handle different UDP message types
                    if message.msg_type == MessageType.UDP_TOPOLOGY:
                        self._handle_udp_topology(message, address)
                    elif message.msg_type == MessageType.UDP_STATUS:
                        self._handle_udp_status(message, address)
                    elif message.msg_type == MessageType.UDP_TYPING:
                        self._handle_udp_typing(message, address)
                    elif message.msg_type == MessageType.UDP_ACK:
                        self._handle_udp_ack(message, address)
                
            except Exception as e:
                if self.running:
                    self.logger.error(f"Error in UDP handler: {e}")
                time.sleep(0.1)  # Brief pause on error
    
    def _udp_timeout_checker(self):
        """Check for UDP message timeouts and retransmit if necessary."""
        while self.running:
            try:
                # Check for timeouts and retransmit if needed
                pending_count = len(self.udp_reliability.pending_messages)
                if pending_count > 0:
                    self.logger.debug(f"Checking {pending_count} pending UDP messages for timeouts")
                
                    # Let the reliability manager handle timeouts
                self.udp_reliability.check_timeouts(self.udp_socket)
                
                time.sleep(1)  # Check every second
                
            except Exception as e:
                if self.running:
                    self.logger.error(f"Error in UDP timeout checker: {e}")
                time.sleep(1)
    
    def _handle_udp_topology(self, message: Message, address: Tuple[str, int]):
        """Handle UDP topology update message."""
        try:
            self.logger.info(f"Processing UDP topology from {address}: seq_num={message.seq_num}")
            
            # Send ACK
            ack_msg = message.create_udp_ack()
            send_udp_message(self.udp_socket, ack_msg, address)
            self.logger.info(f"Sent UDP ACK for seq_num={message.seq_num} to {address}")
            
            # Update user's UDP address
            username = message.sender
            if username in self.users:
                self.users[username].udp_address = address
                
                # Broadcast topology update to all clients via UDP
                topology_data = json.loads(message.content)
                self._broadcast_udp_topology(topology_data)
            
        except Exception as e:
            self.logger.error(f"Error handling UDP topology: {e}")
    
    def _handle_udp_status(self, message: Message, address: Tuple[str, int]):
        """Handle UDP status update message."""
        try:
            self.logger.info(f"Processing UDP status from {address}: seq_num={message.seq_num}")
            
            # Send ACK
            ack_msg = message.create_udp_ack()
            send_udp_message(self.udp_socket, ack_msg, address)
            self.logger.info(f"Sent UDP ACK for seq_num={message.seq_num} to {address}")
            
            # Update user's UDP address and status
            username = message.sender
            if username in self.users:
                self.users[username].udp_address = address
                self.users[username].status = message.content
                
                # Broadcast status update to all clients via UDP
                self._broadcast_udp_status(username, message.content)
            
        except Exception as e:
            self.logger.error(f"Error handling UDP status: {e}")
    
    def _handle_udp_typing(self, message: Message, address: Tuple[str, int]):
        """Handle UDP typing indicator message."""
        try:
            self.logger.info(f"Processing UDP typing from {address}: seq_num={message.seq_num}")
            
            # Send ACK
            ack_msg = message.create_udp_ack()
            send_udp_message(self.udp_socket, ack_msg, address)
            self.logger.info(f"Sent UDP ACK for seq_num={message.seq_num} to {address}")
            
            # Update user's UDP address
            username = message.sender
            if username in self.users:
                self.users[username].udp_address = address
                
                # Broadcast typing indicator to all clients via UDP
                typing_data = json.loads(message.content)
                self._broadcast_udp_typing(username, typing_data.get("typing", False))
            
        except Exception as e:
            self.logger.error(f"Error handling UDP typing: {e}")
    
    def _handle_udp_ack(self, message: Message, address: Tuple[str, int]):
        """Handle UDP acknowledgment message."""
        try:
            self.logger.info(f"Processing UDP ACK from {address}: ack_num={message.ack_num}")
            
            # Process the ACK in reliability manager
            if self.udp_reliability.handle_ack(message):
                self.logger.info(f"Successfully processed ACK for seq_num={message.ack_num}")
            else:
                self.logger.warning(f"Unknown ACK received: ack_num={message.ack_num}")
                
        except Exception as e:
            self.logger.error(f"Error handling UDP ACK: {e}")
    
    def _broadcast_udp_topology(self, topology_data: dict):
        """Broadcast topology update via UDP to all connected clients."""
        try:
            self.logger.info(f"Broadcasting UDP topology update")
            
            for other_username, user_conn in self.users.items():
                if user_conn.udp_address:
                    # Create UDP topology message
                    seq_num = self.udp_reliability.get_next_seq_num()
                    udp_msg = MessageFactory.create_udp_topology(
                        "SERVER", topology_data, seq_num
                    )
                    
                    # Send with reliability
                    self.udp_reliability.send_with_reliability(
                        self.udp_socket, udp_msg, user_conn.udp_address
                    )
                    self.logger.info(f"Sent UDP topology to {other_username} (seq_num={seq_num})")
            
        except Exception as e:
            self.logger.error(f"Error broadcasting UDP topology: {e}")
    
    def _broadcast_udp_status(self, username: str, status: str):
        """Broadcast status update via UDP to all connected clients."""
        try:
            self.logger.info(f"Broadcasting UDP status update for {username}: {status}")
            
            for other_username, user_conn in self.users.items():
                if other_username != username and user_conn.udp_address:
                    # Create UDP status message
                    seq_num = self.udp_reliability.get_next_seq_num()
                    udp_msg = MessageFactory.create_udp_status(
                        username, status, seq_num
                    )
                    
                    # Send with reliability
                    self.udp_reliability.send_with_reliability(
                        self.udp_socket, udp_msg, user_conn.udp_address
                    )
                    self.logger.info(f"Sent UDP status to {other_username} (seq_num={seq_num})")
            
        except Exception as e:
            self.logger.error(f"Error broadcasting UDP status: {e}")
    
    def _broadcast_udp_typing(self, username: str, is_typing: bool):
        """Broadcast typing indicator via UDP to all connected clients."""
        try:
            self.logger.info(f"Broadcasting UDP typing indicator for {username}: {is_typing}")
            
            for other_username, user_conn in self.users.items():
                if other_username != username and user_conn.udp_address:
                    # Create UDP typing message
                    seq_num = self.udp_reliability.get_next_seq_num()
                    udp_msg = MessageFactory.create_udp_typing(
                        username, is_typing, seq_num
                    )
                    
                    # Send with reliability
                    self.udp_reliability.send_with_reliability(
                        self.udp_socket, udp_msg, user_conn.udp_address
                    )
                    self.logger.info(f"Sent UDP typing to {other_username} (seq_num={seq_num})")
            
        except Exception as e:
            self.logger.error(f"Error broadcasting UDP typing: {e}")
    
    def _broadcast_topology(self):
        """Broadcast current topology to all connected clients."""
        try:
            # Create topology message
            topology_msg = Message(
                msg_type=MessageType.DISCOVER_RESP,
                sender="SERVER",
                content=json.dumps(self.topology),
                msg_id=f"topo_{int(time.time() * 1000)}"
            )
            
            # Log current topology
            self.logger.info(f"Broadcasting topology: {self.topology}")
            
            # Send to all clients
            for username, user_conn in self.users.items():
                try:
                    send_message(user_conn.socket, topology_msg)
                    self.logger.info(f"Sent topology to {username}")
                except Exception as e:
                    self.logger.error(f"Error sending topology to {username}: {e}")
            
            self.logger.info("Topology broadcast completed")
            
        except Exception as e:
            self.logger.error(f"Error in topology broadcast: {e}")
    
    def _handle_client(self, client_socket: socket.socket, address: tuple):
        """
        Handle a client connection.
        
        Args:
            client_socket: Socket for the client connection
            address: Client address tuple (host, port)
        """
        username = None
        try:
            # Wait for initial connection message
            message = receive_message(client_socket)
            if not message or message.msg_type != MessageType.CONNECT:
                raise ValueError("Invalid initial message")
            
            username = message.sender
            self.logger.info(f"Client {username} attempting to connect")
            
            # Validate username
            if username in self.users:
                error_msg = Message(
                    msg_type=MessageType.ERROR,
                    sender="SERVER",
                    content="Username already taken",
                    msg_id=f"error_{message.msg_id}"
                )
                send_message(client_socket, error_msg)
                self.logger.warning(f"Username {username} already taken")
                return
            
            # Create new user connection
            user_conn = UserConnection(socket=client_socket)
            self.users[username] = user_conn
            
            # Connect with all existing users
            for other_username in self.users.keys():
                if other_username != username:
                    user_conn.connections.add(other_username)
                    self.users[other_username].connections.add(username)
            
            # Send connection acknowledgment
            ack_msg = Message(
                msg_type=MessageType.CONNECT_ACK,
                sender="SERVER",
                content=f"Welcome {username}!",
                msg_id=f"ack_{message.msg_id}"
            )
            send_message(client_socket, ack_msg)
            self.logger.info(f"Client {username} connected successfully")
            
            # --- YENİ: Mesaj geçmişini gönder ---
            if self.message_history:
                history_msg = MessageFactory.create_history(self.message_history)
                send_message(client_socket, history_msg)

            # Broadcast new user to all clients
            self._broadcast_status(username, "joined")
            # Topology güncellemesi
            self._broadcast_topology()
            
            # Send current user list to new user
            self._send_user_list(username)
            
            # Send channel list to new user
            self._send_channel_list(username)
            
            # Main client message loop
            while self.running:
                message = receive_message(client_socket)
                if not message:
                    break
                
                # Handle different message types
                if message.msg_type == MessageType.CHAT:
                    self._handle_chat_message(message)
                elif message.msg_type == MessageType.DISCOVER:
                    self._handle_discover_message(message)
                elif message.msg_type == MessageType.STATUS:
                    self._handle_status_message(message)
                elif message.msg_type == MessageType.DISCONNECT:
                    break
                # Channel system message handlers
                elif message.msg_type == MessageType.CHANNEL_CREATE:
                    self._handle_channel_create(message)
                elif message.msg_type == MessageType.CHANNEL_JOIN:
                    self._handle_channel_join(message)
                elif message.msg_type == MessageType.CHANNEL_LEAVE:
                    self._handle_channel_leave(message)
                elif message.msg_type == MessageType.CHANNEL_MESSAGE:
                    self._handle_channel_message(message)
                # Security message handlers
                elif message.msg_type == MessageType.KEY_EXCHANGE:
                    self._handle_key_exchange(message)
                elif message.msg_type == MessageType.KEY_REQUEST:
                    self._handle_key_request(message)
                # AVATAR mesajı işleme
                elif getattr(message, 'msg_type', None) == 'AVATAR' or (hasattr(message, 'msg_type') and message.msg_type == 'AVATAR'):
                    # Avatar güncelle
                    if username in self.users:
                        self.users[username].avatar_b64 = message.content
                        self.logger.info(f"Updated avatar for {username}")
                        # Tüm kullanıcılara güncel kullanıcı listesini gönder
                        for user in self.users:
                            self._send_user_list(user)
        
        except Exception as e:
            self.logger.error(f"Error handling client {username}: {e}")
        finally:
            if username:
                self._handle_client_disconnect(username)
    
    def _handle_client_disconnect(self, username: str):
        """Handle client disconnection."""
        try:
            self.logger.info(f"Client {username} disconnected")
            
            # Remove user from all channels
            user_channels = channel_manager.get_user_channels(username)
            for channel_info in user_channels:
                channel_manager.leave_channel(channel_info['id'], username)
            
            # Remove user from topology
            if username in self.users:
                user_conn = self.users[username]
                for other_username in user_conn.connections:
                    if other_username in self.users:
                        self.users[other_username].connections.discard(username)
                
                # Close socket
                try:
                    user_conn.socket.close()
                except:
                    pass
                
                # Remove from users dict
                del self.users[username]
            
            # Broadcast user left
            self._broadcast_status(username, "left")
            
            # Update topology
            self._broadcast_topology()
        
        except Exception as e:
            self.logger.error(f"Error handling client disconnect for {username}: {e}")
    
    def _handle_chat_message(self, message: Message):
        """Handle incoming chat message."""
        try:
            # Mesajı geçmişe ekle
            self.message_history.append(message)
            # Sadece yeni mesajı tüm kullanıcılara gönder
            for user_conn in self.users.values():
                send_message(user_conn.socket, message)
            # Sadece gönderen kullanıcıya ACK gönder
            if message.sender in self.users:
                ack_msg = message.create_ack()
                send_message(self.users[message.sender].socket, ack_msg)
        except Exception as e:
            self.logger.error(f"Error handling chat message: {e}")
    
    def _handle_discover_message(self, message: Message):
        """Handle network discovery request."""
        try:
            self.logger.info(f"Handling discover request from {message.sender}")
            # Create discovery response with current connections, status, and avatar
            if message.sender in self.users:
                sender_conn = self.users[message.sender];
                response = Message(
                    msg_type=MessageType.DISCOVER_RESP,
                    sender="SERVER",
                    content=json.dumps({
                        name: {
                            "connections": list(user.connections),
                            "avatar": user.avatar_b64,
                            "status": user.status
                        }
                        for name, user in self.users.items()
                    }),
                    msg_id=f"disc_resp_{message.msg_id}"
                )
                send_message(sender_conn.socket, response)
                self.logger.info(f"Sent topology to {message.sender}")
        except Exception as e:
            self.logger.error(f"Error handling discover message: {e}")
    
    def _handle_status_message(self, message: Message):
        """Handle status update message."""
        try:
            username = message.sender
            new_status = message.content
            
            if username in self.users:
                self.users[username].status = new_status
                self.logger.info(f"Updated status for {username}: {new_status}")
                
                # Broadcast status update to all clients
                self._broadcast_status(username, new_status)
                
                # Send ACK to sender
                ack_msg = message.create_ack()
                send_message(self.users[username].socket, ack_msg)
            
        except Exception as e:
            self.logger.error(f"Error handling status message: {e}")
    
    def _broadcast_status(self, username: str, status: str):
        """Broadcast status update to all connected clients."""
        try:
            status_msg = Message(
                msg_type=MessageType.STATUS,
                sender=username,
                content=status,
                msg_id=f"status_{int(time.time() * 1000)}"
            )
            
            for user_conn in self.users.values():
                try:
                    send_message(user_conn.socket, status_msg)
                except Exception as e:
                    self.logger.error(f"Error broadcasting status: {e}")
        
        except Exception as e:
            self.logger.error(f"Error in status broadcast: {e}")
    
    def _send_user_list(self, username: str):
        """Send current user list to a specific user."""
        try:
            if username not in self.users:
                return
            
            user_list = []
            for name, user_conn in self.users.items():
                user_info = {
                    "username": name,
                    "status": user_conn.status,
                    "avatar": user_conn.avatar_b64
                }
                user_list.append(user_info)
            
            # Send user list via TCP
            user_list_msg = Message(
                msg_type=MessageType.DISCOVER_RESP,
                sender="SERVER",
                content=json.dumps(user_list),
                msg_id=f"user_list_{int(time.time() * 1000)}"
            )
            send_message(self.users[username].socket, user_list_msg)
            
        except Exception as e:
            self.logger.error(f"Error sending user list to {username}: {e}")
    
    def _message_router(self):
        """Background thread for routing messages between clients."""
        while self.running:
            try:
                # Process any queued messages
                time.sleep(0.1)  # Brief pause
            except Exception as e:
                if self.running:
                    self.logger.error(f"Error in message router: {e}")
    
    # Channel system handlers
    def _handle_channel_create(self, message: Message):
        """Handle channel creation request."""
        try:
            username = message.sender
            channel_data = json.loads(message.content)
            
            channel_name = channel_data.get("name")
            is_encrypted = channel_data.get("is_encrypted", True)
            is_private = channel_data.get("is_private", False)
            password = channel_data.get("password")
            
            # Create channel
            channel_id = channel_manager.create_channel(
                channel_name, username, is_encrypted, is_private, password
            )
            
            # Send channel info to creator
            channel_info = channel_manager.channels[channel_id].copy()
            channel_info.pop('key', None)  # Don't send key
            channel_info.pop('password_hash', None)  # Don't send password hash
            # JSON serializable için members'ı list'e çevir
            if 'members' in channel_info:
                channel_info['members'] = list(channel_info['members'])
            
            # Send CHANNEL_CREATE response (not CHANNEL_INFO)
            response = Message(
                msg_type=MessageType.CHANNEL_CREATE,
                sender="SERVER",
                content=json.dumps(channel_info),
                msg_id=f"channel_create_resp_{int(time.time() * 1000)}"
            )
            send_message(self.users[username].socket, response)
            
            # Broadcast channel list update to all users
            self._broadcast_channel_list()
            
            self.logger.info(f"Channel '{channel_name}' created by {username}")
            
        except Exception as e:
            self.logger.error(f"Error handling channel create: {e}")
            # Send error response
            error_msg = message.create_error(f"Failed to create channel: {e}")
            if message.sender in self.users:
                send_message(self.users[message.sender].socket, error_msg)
    
    def _handle_channel_join(self, message: Message):
        """Handle channel join request."""
        try:
            username = message.sender
            join_data = json.loads(message.content)
            
            channel_id = join_data.get("channel_id")
            password = join_data.get("password")
            
            # Try to join channel
            success = channel_manager.join_channel(channel_id, username, password)
            
            if success:
                # Send channel info to user
                channel_info = channel_manager.channels[channel_id].copy()
                channel_info.pop('key', None)
                channel_info.pop('password_hash', None)
                if 'members' in channel_info:
                    channel_info['members'] = list(channel_info['members'])
                # Send CHANNEL_JOIN response (not CHANNEL_INFO)
                response = Message(
                    msg_type=MessageType.CHANNEL_JOIN,
                    sender="SERVER",
                    content=json.dumps(channel_info),
                    msg_id=f"channel_join_resp_{int(time.time() * 1000)}"
                )
                send_message(self.users[username].socket, response)
                
                # Send channel history if available
                if channel_id in self.channel_history:
                    history_msg = MessageFactory.create_history(self.channel_history[channel_id])
                    history_msg.channel_id = channel_id
                    send_message(self.users[username].socket, history_msg)
                
                # Notify other channel members
                members = channel_manager.get_channel_members(channel_id)
                for member in members:
                    if member != username and member in self.users:
                        join_notification = Message(
                            msg_type=MessageType.CHANNEL_MESSAGE,
                            sender="SERVER",
                            content=f"{username} joined the channel",
                            channel_id=channel_id,
                            msg_id=f"join_notif_{int(time.time() * 1000)}"
                        )
                        send_message(self.users[member].socket, join_notification)
                
                self.logger.info(f"{username} joined channel {channel_id}")
            else:
                # Send error response
                error_msg = message.create_error("Failed to join channel. Check if channel exists and password is correct.")
                send_message(self.users[username].socket, error_msg)
            
        except Exception as e:
            self.logger.error(f"Error handling channel join: {e}")
            error_msg = message.create_error(f"Failed to join channel: {e}")
            if message.sender in self.users:
                send_message(self.users[message.sender].socket, error_msg)
    
    def _handle_channel_leave(self, message: Message):
        """Handle channel leave request."""
        try:
            username = message.sender
            channel_id = message.content
            
            # Leave channel
            channel_manager.leave_channel(channel_id, username)
            
            # Notify other channel members
            members = channel_manager.get_channel_members(channel_id)
            for member in members:
                if member in self.users:
                    leave_notification = Message(
                        msg_type=MessageType.CHANNEL_MESSAGE,
                        sender="SERVER",
                        content=f"{username} left the channel",
                        channel_id=channel_id,
                        msg_id=f"leave_notif_{int(time.time() * 1000)}"
                    )
                    send_message(self.users[member].socket, leave_notification)
            
            self.logger.info(f"{username} left channel {channel_id}")
            
        except Exception as e:
            self.logger.error(f"Error handling channel leave: {e}")
    
    def _handle_channel_message(self, message: Message):
        """Handle channel message."""
        try:
            username = message.sender
            content = message.content
            channel_id = message.channel_id
            
            if not channel_id:
                return
            
            # Check if user is member of channel
            members = channel_manager.get_channel_members(channel_id)
            if username not in members:
                error_msg = message.create_error("You are not a member of this channel")
                send_message(self.users[username].socket, error_msg)
                return
            
            # Encrypt message if channel is encrypted
            if channel_manager.is_channel_encrypted(channel_id):
                encrypted_content = channel_manager.encrypt_channel_message(content, channel_id)
                message.content = encrypted_content
            
            # Store in channel history
            if channel_id not in self.channel_history:
                self.channel_history[channel_id] = []
            self.channel_history[channel_id].append(message)
            
            # Send to all channel members
            for member in members:
                if member in self.users:
                    try:
                        send_message(self.users[member].socket, message)
                    except Exception as e:
                        self.logger.error(f"Error sending channel message to {member}: {e}")
            
            # Send ACK to sender
            ack_msg = message.create_ack()
            send_message(self.users[username].socket, ack_msg)
            
        except Exception as e:
            self.logger.error(f"Error handling channel message: {e}")
    
    def _send_channel_list(self, username: str):
        """Send channel list to a specific user."""
        try:
            if username not in self.users:
                return
            
            channels = channel_manager.get_user_channels(username)
            # Her kanalın 'members' alanını list'e çevir
            for channel_info in channels:
                if 'members' in channel_info:
                    channel_info['members'] = list(channel_info['members'])
            response = MessageFactory.create_channel_list(channels)
            send_message(self.users[username].socket, response)
            
        except Exception as e:
            self.logger.error(f"Error sending channel list to {username}: {e}")
    
    def _broadcast_channel_list(self):
        """Broadcast channel list to all users."""
        try:
            for username in self.users:
                self._send_channel_list(username)
        except Exception as e:
            self.logger.error(f"Error broadcasting channel list: {e}")
    
    # Security handlers
    def _handle_key_exchange(self, message: Message):
        """Handle key exchange message."""
        try:
            username = message.sender
            public_key = message.content
            
            # Store user's public key
            if username in self.users:
                self.users[username].public_key = public_key
                encryption_manager.add_peer_public_key(username, public_key.encode())
                self.logger.info(f"Stored public key for {username}")
            
        except Exception as e:
            self.logger.error(f"Error handling key exchange: {e}")
    
    def _handle_key_request(self, message: Message):
        """Handle key request message."""
        try:
            username = message.sender
            channel_id = message.content
            
            # Check if user is member of channel
            members = channel_manager.get_channel_members(channel_id)
            if username not in members:
                error_msg = message.create_error("You are not a member of this channel")
                send_message(self.users[username].socket, error_msg)
                return
            
            # Get channel key and encrypt it with user's public key
            if username in self.users and self.users[username].public_key:
                channel_key = encryption_manager.get_channel_key(channel_id)
                if channel_key:
                    encrypted_key = encryption_manager.encrypt_with_public_key(channel_key, username)
                    response = MessageFactory.create_key_response(channel_id, encrypted_key.decode())
                    send_message(self.users[username].socket, response)
                else:
                    error_msg = message.create_error("Channel key not found")
                    send_message(self.users[username].socket, error_msg)
            else:
                error_msg = message.create_error("Public key not available")
                send_message(self.users[username].socket, error_msg)
            
        except Exception as e:
            self.logger.error(f"Error handling key request: {e}")
            error_msg = message.create_error(f"Failed to provide key: {e}")
            if message.sender in self.users:
                send_message(self.users[message.sender].socket, error_msg)
    
    @property
    def topology(self):
        # Her kullanıcı için bağlantı ve status bilgisini döndür
        topology = {}
        for username, user_conn in self.users.items():
            topology[username] = {
                "connections": list(user_conn.connections),
                "avatar": user_conn.avatar_b64,
                "status": user_conn.status
            }
        return topology


def main():
    """Main function to run the chat server."""
    server = ChatServer()
    try:
        server.start()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.stop()


if __name__ == "__main__":
    main() 