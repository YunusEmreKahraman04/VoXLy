"""
Message protocol implementation for the chat application.
Defines the structure and types of messages exchanged between clients and server.
"""

import json
import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Dict, Any


class MessageType(Enum):
    """Types of messages that can be exchanged in the chat system."""
    CONNECT = "CONNECT"           # Initial connection request
    CONNECT_ACK = "CONNECT_ACK"   # Connection acknowledgment
    CHAT = "CHAT"                # Regular chat message
    DISCOVER = "DISCOVER"        # Network topology discovery
    DISCOVER_RESP = "DISCOVER_RESP"  # Discovery response
    STATUS = "STATUS"            # User status update
    ACK = "ACK"                  # Message acknowledgment
    ERROR = "ERROR"              # Error message
    DISCONNECT = "DISCONNECT"    # Client disconnection
    HISTORY = "HISTORY"          # Chat history transfer
    
    # Channel system message types
    CHANNEL_CREATE = "CHANNEL_CREATE"        # Create a new channel
    CHANNEL_JOIN = "CHANNEL_JOIN"            # Join a channel
    CHANNEL_LEAVE = "CHANNEL_LEAVE"          # Leave a channel
    CHANNEL_MESSAGE = "CHANNEL_MESSAGE"      # Message sent to a specific channel
    CHANNEL_LIST = "CHANNEL_LIST"            # List of available channels
    CHANNEL_INFO = "CHANNEL_INFO"            # Channel information
    CHANNEL_MEMBERS = "CHANNEL_MEMBERS"      # List of channel members
    
    # Security and encryption message types
    KEY_EXCHANGE = "KEY_EXCHANGE"            # Exchange encryption keys
    KEY_REQUEST = "KEY_REQUEST"              # Request encryption key
    KEY_RESPONSE = "KEY_RESPONSE"            # Response with encryption key
    
    # UDP specific message types
    UDP_TOPOLOGY = "UDP_TOPOLOGY"    # Network topology updates via UDP
    UDP_STATUS = "UDP_STATUS"        # Status updates via UDP
    UDP_TYPING = "UDP_TYPING"        # Typing indicators via UDP
    UDP_ACK = "UDP_ACK"              # UDP acknowledgment


@dataclass
class Message:
    """
    Represents a message in the chat system.
    All messages follow this structure for consistency.
    """
    msg_type: MessageType
    sender: str
    content: str
    timestamp: float = time.time()
    msg_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    
    # Channel-specific fields
    channel_id: Optional[str] = None         # Channel ID for channel messages
    
    # UDP reliability fields
    seq_num: Optional[int] = None      # Sequence number for UDP reliability
    ack_num: Optional[int] = None      # Acknowledgment number for UDP reliability
    is_udp: bool = False               # Flag to indicate if this is a UDP message

    def to_json(self) -> str:
        """Convert message to JSON string for transmission."""
        return json.dumps({
            "type": self.msg_type.value,
            "sender": self.sender,
            "content": self.content,
            "timestamp": self.timestamp,
            "msg_id": self.msg_id,
            "metadata": self.metadata or {},
            "channel_id": self.channel_id,
            "seq_num": self.seq_num,
            "ack_num": self.ack_num,
            "is_udp": self.is_udp
        })

    @classmethod
    def from_json(cls, json_str: str) -> 'Message':
        """Create a Message object from a JSON string."""
        data = json.loads(json_str)
        return cls(
            msg_type=MessageType(data["type"]),
            sender=data["sender"],
            content=data["content"],
            timestamp=data["timestamp"],
            msg_id=data.get("msg_id"),
            metadata=data.get("metadata", {}),
            channel_id=data.get("channel_id"),
            seq_num=data.get("seq_num"),
            ack_num=data.get("ack_num"),
            is_udp=data.get("is_udp", False)
        )

    def create_ack(self) -> 'Message':
        """Create an acknowledgment message for this message."""
        return Message(
            msg_type=MessageType.ACK,
            sender="SERVER",
            content=f"ACK for message {self.msg_id}",
            msg_id=f"ack_{self.msg_id}",
            metadata={"original_msg_id": self.msg_id},
            channel_id=self.channel_id,
            ack_num=self.seq_num if self.seq_num else None
        )

    def create_udp_ack(self) -> 'Message':
        """Create a UDP acknowledgment message for this message."""
        return Message(
            msg_type=MessageType.UDP_ACK,
            sender="SERVER",
            content=f"UDP ACK for message {self.msg_id}",
            msg_id=f"udp_ack_{self.msg_id}",
            metadata={"original_msg_id": self.msg_id},
            channel_id=self.channel_id,
            ack_num=self.seq_num if self.seq_num else None,
            is_udp=True
        )

    def create_error(self, error_msg: str) -> 'Message':
        """Create an error message in response to this message."""
        return Message(
            msg_type=MessageType.ERROR,
            sender="SERVER",
            content=error_msg,
            msg_id=f"error_{self.msg_id}",
            metadata={"original_msg_id": self.msg_id},
            channel_id=self.channel_id
        )


class MessageFactory:
    """Factory class for creating different types of messages."""

    @staticmethod
    def create_connect(username: str) -> Message:
        """Create a connection request message."""
        return Message(
            msg_type=MessageType.CONNECT,
            sender=username,
            content="Connection request",
            msg_id=f"conn_{int(time.time() * 1000)}"
        )

    @staticmethod
    def create_chat(username: str, content: str) -> Message:
        """Create a chat message."""
        return Message(
            msg_type=MessageType.CHAT,
            sender=username,
            content=content,
            msg_id=f"chat_{int(time.time() * 1000)}"
        )

    @staticmethod
    def create_discover(username: str) -> Message:
        """Create a network discovery message."""
        return Message(
            msg_type=MessageType.DISCOVER,
            sender=username,
            content="Network discovery request",
            msg_id=f"disc_{int(time.time() * 1000)}"
        )

    @staticmethod
    def create_status(username: str, status: str) -> Message:
        """Create a status update message."""
        return Message(
            msg_type=MessageType.STATUS,
            sender=username,
            content=status,
            msg_id=f"status_{int(time.time() * 1000)}"
        )

    @staticmethod
    def create_disconnect(username: str) -> Message:
        """Create a disconnection message."""
        return Message(
            msg_type=MessageType.DISCONNECT,
            sender=username,
            content="Disconnecting",
            msg_id=f"disc_{int(time.time() * 1000)}"
        )

    @staticmethod
    def create_history(messages: list) -> Message:
        """Create a chat history message."""
        return Message(
            msg_type=MessageType.HISTORY,
            sender="SERVER",
            content=json.dumps([m.to_json() for m in messages]),
            msg_id=f"history_{int(time.time() * 1000)}"
        )
    
    # Channel message factory methods
    @staticmethod
    def create_channel_create(username: str, channel_name: str, is_encrypted: bool = True, 
                            is_private: bool = False, password: Optional[str] = None) -> Message:
        """Create a channel creation message."""
        channel_data = {
            "name": channel_name,
            "is_encrypted": is_encrypted,
            "is_private": is_private,
            "password": password
        }
        return Message(
            msg_type=MessageType.CHANNEL_CREATE,
            sender=username,
            content=json.dumps(channel_data),
            msg_id=f"channel_create_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_channel_join(username: str, channel_id: str, password: Optional[str] = None) -> Message:
        """Create a channel join message."""
        join_data = {
            "channel_id": channel_id,
            "password": password
        }
        return Message(
            msg_type=MessageType.CHANNEL_JOIN,
            sender=username,
            content=json.dumps(join_data),
            msg_id=f"channel_join_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_channel_leave(username: str, channel_id: str) -> Message:
        """Create a channel leave message."""
        return Message(
            msg_type=MessageType.CHANNEL_LEAVE,
            sender=username,
            content=channel_id,
            channel_id=channel_id,
            msg_id=f"channel_leave_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_channel_message(username: str, content: str, channel_id: str) -> Message:
        """Create a channel message."""
        return Message(
            msg_type=MessageType.CHANNEL_MESSAGE,
            sender=username,
            content=content,
            channel_id=channel_id,
            msg_id=f"channel_msg_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_channel_list(channels: list) -> Message:
        """Create a channel list message."""
        return Message(
            msg_type=MessageType.CHANNEL_LIST,
            sender="SERVER",
            content=json.dumps(channels),
            msg_id=f"channel_list_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_channel_info(channel_info: dict) -> Message:
        """Create a channel info message."""
        return Message(
            msg_type=MessageType.CHANNEL_INFO,
            sender="SERVER",
            content=json.dumps(channel_info),
            msg_id=f"channel_info_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_channel_members(channel_id: str, members: list) -> Message:
        """Create a channel members message."""
        return Message(
            msg_type=MessageType.CHANNEL_MEMBERS,
            sender="SERVER",
            content=json.dumps(members),
            channel_id=channel_id,
            msg_id=f"channel_members_{int(time.time() * 1000)}"
        )
    
    # Security message factory methods
    @staticmethod
    def create_key_exchange(username: str, public_key: str) -> Message:
        """Create a key exchange message."""
        return Message(
            msg_type=MessageType.KEY_EXCHANGE,
            sender=username,
            content=public_key,
            msg_id=f"key_exchange_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_key_request(username: str, channel_id: str) -> Message:
        """Create a key request message."""
        return Message(
            msg_type=MessageType.KEY_REQUEST,
            sender=username,
            content=channel_id,
            channel_id=channel_id,
            msg_id=f"key_request_{int(time.time() * 1000)}"
        )
    
    @staticmethod
    def create_key_response(channel_id: str, encrypted_key: str) -> Message:
        """Create a key response message."""
        return Message(
            msg_type=MessageType.KEY_RESPONSE,
            sender="SERVER",
            content=encrypted_key,
            channel_id=channel_id,
            msg_id=f"key_response_{int(time.time() * 1000)}"
        )
    
    # UDP message factory methods
    @staticmethod
    def create_udp_topology(username: str, topology_data: dict, seq_num: int) -> Message:
        """Create a UDP topology update message."""
        return Message(
            msg_type=MessageType.UDP_TOPOLOGY,
            sender=username,
            content=json.dumps(topology_data),
            msg_id=f"udp_top_{int(time.time() * 1000)}",
            seq_num=seq_num,
            is_udp=True
        )
    
    @staticmethod
    def create_udp_status(username: str, status: str, seq_num: int) -> Message:
        """Create a UDP status update message."""
        return Message(
            msg_type=MessageType.UDP_STATUS,
            sender=username,
            content=status,
            msg_id=f"udp_status_{int(time.time() * 1000)}",
            seq_num=seq_num,
            is_udp=True
        )
    
    @staticmethod
    def create_udp_typing(username: str, is_typing: bool, seq_num: int) -> Message:
        """Create a UDP typing indicator message."""
        return Message(
            msg_type=MessageType.UDP_TYPING,
            sender=username,
            content=json.dumps({"typing": is_typing}),
            msg_id=f"udp_typing_{int(time.time() * 1000)}",
            seq_num=seq_num,
            is_udp=True
        ) 