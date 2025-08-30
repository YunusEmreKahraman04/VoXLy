"""
Test suite for the chat application.
"""

import unittest
import socket
import threading
import time
from typing import List, Optional

from ..common.message import Message, MessageType, MessageFactory
from ..common.utils import send_message, receive_message
from ..server.server import ChatServer
from ..client.client import ChatClient


class TestChatApplication(unittest.TestCase):
    """Test cases for the chat application."""
    
    def setUp(self):
        """Set up test environment."""
        # Start server
        self.server = ChatServer(host='localhost', port=8000)
        self.server_thread = threading.Thread(target=self.server.start)
        self.server_thread.daemon = True
        self.server_thread.start()
        
        # Give server time to start
        time.sleep(1)
    
    def tearDown(self):
        """Clean up test environment."""
        self.server.stop()
        self.server_thread.join(timeout=1)
    
    def test_server_startup(self):
        """Test server starts correctly."""
        self.assertTrue(self.server.running)
        self.assertIsNotNone(self.server.port)
    
    def test_client_connection(self):
        """Test client can connect to server."""
        client = ChatClient(host='localhost', port=self.server.port)
        self.assertTrue(client.connect("testuser"))
        self.assertTrue(client.connected)
        client.disconnect()
    
    def test_duplicate_username(self):
        """Test server rejects duplicate usernames."""
        # First client connects
        client1 = ChatClient(host='localhost', port=self.server.port)
        self.assertTrue(client1.connect("testuser"))
        
        # Second client tries to use same username
        client2 = ChatClient(host='localhost', port=self.server.port)
        self.assertFalse(client2.connect("testuser"))
        
        client1.disconnect()
        client2.disconnect()
    
    def test_chat_message(self):
        """Test chat message exchange."""
        # Connect two clients
        client1 = ChatClient(host='localhost', port=self.server.port)
        client2 = ChatClient(host='localhost', port=self.server.port)
        
        self.assertTrue(client1.connect("user1"))
        self.assertTrue(client2.connect("user2"))
        
        # Create message
        message = MessageFactory.create_chat("user1", "Hello, World!")
        
        # Track received messages
        received_messages: List[Message] = []
        
        def on_message(msg: Message):
            received_messages.append(msg)
        
        client2.register_message_callback(on_message)
        
        # Send message
        self.assertTrue(client1.send_message("Hello, World!"))
        
        # Wait for message to be received
        time.sleep(0.5)
        
        # Verify message was received
        self.assertEqual(len(received_messages), 1)
        self.assertEqual(received_messages[0].content, "Hello, World!")
        self.assertEqual(received_messages[0].sender, "user1")
        
        client1.disconnect()
        client2.disconnect()
    
    def test_network_topology(self):
        """Test network topology discovery."""
        # Connect three clients
        clients = []
        for i in range(3):
            client = ChatClient(host='localhost', port=self.server.port)
            self.assertTrue(client.connect(f"user{i}"))
            clients.append(client)
        
        # Wait for topology to update
        time.sleep(0.5)
        
        # Check topology for each client
        for client in clients:
            self.assertEqual(len(client.topology), 3)
            for other_client in clients:
                self.assertIn(other_client.username, client.topology)
        
        # Disconnect clients
        for client in clients:
            client.disconnect()
    
    def test_status_updates(self):
        """Test user status updates."""
        # Connect client
        client = ChatClient(host='localhost', port=self.server.port)
        self.assertTrue(client.connect("testuser"))
        
        # Track status updates
        status_updates: List[str] = []
        
        def on_status(status: str):
            status_updates.append(status)
        
        client.register_status_callback(on_status)
        
        # Update status
        self.assertTrue(client.update_status("away"))
        
        # Wait for status update
        time.sleep(0.5)
        
        # Verify status was updated
        self.assertTrue(any("away" in status for status in status_updates))
        
        client.disconnect()


if __name__ == '__main__':
    unittest.main() 