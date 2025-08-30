"""
GUI implementation for the chat client using customtkinter.
"""

import tkinter as tk
from tkinter import messagebox, Text, Scrollbar
import customtkinter as ctk
from typing import Dict, Set, Optional, List
import json
import networkx as nx
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from ..common.message import Message, MessageType
from ..common.utils import format_message


class ChatGUI:
    """
    Graphical user interface for the chat client.
    """
    
    def __init__(self, client):
        """
        Initialize the GUI.
        
        Args:
            client: ChatClient instance
        """
        self.client = client
        self.connected_users: List[str] = []  # Track connected users
        self.user_list = None  # Initialize to None
        self.user_list_scrollbar = None  # Initialize scrollbar
        self.topology_canvas = None  # Initialize to None
        self.current_canvas = None  # For topology graph
        self.user_list_tags = {}  # Store user list tags
        
        # Register callbacks
        self.client.register_message_callback(self._on_message)
        self.client.register_status_callback(self._on_status)
        self.client.register_topology_callback(self.on_topology_update)
        
        # Create main window
        self.window = tk.Tk()
        self.window.title("VoXLy")
        self.window.geometry("1200x800")
        
        # Configure grid
        self.window.grid_columnconfigure(0, weight=1)
        self.window.grid_columnconfigure(1, weight=3)
        self.window.grid_rowconfigure(0, weight=1)
        
        # Create widgets
        self._create_widgets()
        
        # Set theme
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        
        # Start periodic updates
        self._schedule_updates()
    
    def _schedule_updates(self):
        """Schedule periodic updates for the GUI."""
        try:
            # Update user list
            self._update_user_list()
            
            # Request topology update if connected
            if self.client.connected:
                self.client._request_topology()
            
            # Schedule next update
            self.window.after(10000, self._schedule_updates)  # Her 10 saniyede bir güncelle
        except Exception as e:
            print(f"Error in scheduled update: {e}")
            self.window.after(10000, self._schedule_updates)  # Hata durumunda da 10 saniye sonra tekrar dene
    
    def _update_user_list(self):
        """Update the user list display."""
        if not self.user_list:  # Check if user_list exists
            return
            
        try:
            # Get current users from server
            if not self.client.connected:
                return
                
            # Enable editing temporarily
            self.user_list.config(state="normal")
            self.user_list.delete("1.0", "end")
            
            # Add current user first if connected
            if self.client.username:
                self.user_list.insert("end", f"• {self.client.username} (You)\n", "self")
            
            # Add other connected users
            for username in sorted(self.connected_users):
                if username != self.client.username:  # Don't add current user again
                    self.user_list.insert("end", f"• {username}\n", "other")
            
            # Make it read-only again
            self.user_list.config(state="disabled")
            
            # Debug print
            print(f"Current user: {self.client.username}")
            print(f"Displaying users: {self.connected_users}")
            
        except Exception as e:
            print(f"Error updating user list: {e}")
    
    def _create_widgets(self):
        """Create and arrange GUI widgets."""
        # Left panel (user list and topology)
        left_panel = ctk.CTkFrame(self.window)
        left_panel.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        left_panel.grid_columnconfigure(0, weight=1)
        left_panel.grid_rowconfigure(1, weight=1)
        
        # User list frame
        user_frame = ctk.CTkFrame(left_panel)
        user_frame.grid(row=0, column=0, padx=5, pady=5, sticky="ew")
        user_frame.grid_columnconfigure(0, weight=1)
        
        # User list label with background
        user_label_frame = ctk.CTkFrame(user_frame, fg_color="#2b2b2b")
        user_label_frame.grid(row=0, column=0, padx=0, pady=0, sticky="ew")
        user_label = ctk.CTkLabel(user_label_frame, 
                                text="Connected Users", 
                                font=("Arial", 14, "bold"),
                                fg_color="#2b2b2b")
        user_label.pack(padx=10, pady=5)
        
        # Create a frame for the text widget and scrollbar
        text_frame = ctk.CTkFrame(user_frame)
        text_frame.grid(row=1, column=0, padx=5, pady=5, sticky="nsew")
        text_frame.grid_columnconfigure(0, weight=1)
        text_frame.grid_rowconfigure(0, weight=1)
        
        # Create scrollbar
        self.user_list_scrollbar = Scrollbar(text_frame)
        self.user_list_scrollbar.grid(row=0, column=1, sticky="ns")
        
        # Create text widget with scrollbar
        self.user_list = Text(text_frame,
                            height=8,
                            width=25,
                            yscrollcommand=self.user_list_scrollbar.set,
                            bg="#1a1a1a",
                            fg="white",
                            font=("Arial", 12),
                            relief="flat",
                            highlightthickness=0)
        self.user_list.grid(row=0, column=0, sticky="nsew")
        self.user_list_scrollbar.config(command=self.user_list.yview)
        
        # Configure tags for user list
        self.user_list.tag_configure("self", foreground="#1f538d")  # Blue for current user
        self.user_list.tag_configure("other", foreground="white")   # White for other users
        
        # Make text widget read-only
        self.user_list.config(state="disabled")
        
        # Topology frame
        topology_frame = ctk.CTkFrame(left_panel)
        topology_frame.grid(row=1, column=0, padx=5, pady=5, sticky="nsew")
        topology_frame.grid_columnconfigure(0, weight=1)
        topology_frame.grid_rowconfigure(1, weight=1)
        
        # Topology label with background
        topology_label_frame = ctk.CTkFrame(topology_frame, fg_color="#2b2b2b")
        topology_label_frame.grid(row=0, column=0, padx=0, pady=0, sticky="ew")
        topology_label = ctk.CTkLabel(topology_label_frame, 
                                    text="Network Topology", 
                                    font=("Arial", 14, "bold"),
                                    fg_color="#2b2b2b")
        topology_label.pack(padx=10, pady=5)
        
        # Topology canvas
        self.topology_canvas = ctk.CTkCanvas(topology_frame, 
                                           bg="#1a1a1a", 
                                           width=200, 
                                           height=300,
                                           highlightthickness=0)
        self.topology_canvas.grid(row=1, column=0, padx=5, pady=5, sticky="nsew")
        
        # Right panel (chat)
        right_panel = ctk.CTkFrame(self.window)
        right_panel.grid(row=0, column=1, padx=10, pady=10, sticky="nsew")
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(0, weight=1)
        right_panel.grid_rowconfigure(1, weight=0)
        
        # Chat display
        self.chat_display = ctk.CTkTextbox(right_panel, 
                                         wrap="word",
                                         font=("Arial", 12))
        self.chat_display.grid(row=0, column=0, padx=5, pady=5, sticky="nsew")
        
        # Input frame
        input_frame = ctk.CTkFrame(right_panel)
        input_frame.grid(row=1, column=0, padx=5, pady=5, sticky="ew")
        input_frame.grid_columnconfigure(0, weight=1)
        
        self.message_input = ctk.CTkEntry(input_frame, 
                                        placeholder_text="Type your message...",
                                        font=("Arial", 12))
        self.message_input.grid(row=0, column=0, padx=5, pady=5, sticky="ew")
        self.message_input.bind("<Return>", self._on_send_message)
        
        send_button = ctk.CTkButton(input_frame, 
                                  text="Send", 
                                  command=self._on_send_message,
                                  font=("Arial", 12))
        send_button.grid(row=0, column=1, padx=5, pady=5)
        
        # Status bar
        self.status_bar = ctk.CTkLabel(self.window, 
                                     text="Not connected",
                                     font=("Arial", 12))
        self.status_bar.grid(row=1, column=0, columnspan=2, padx=10, pady=5, sticky="ew")
        
        # Login dialog
        self._show_login_dialog()
    
    def _show_login_dialog(self):
        """Show login dialog to get username."""
        dialog = ctk.CTkToplevel(self.window)
        dialog.title("Login")
        dialog.geometry("300x150")
        dialog.transient(self.window)
        dialog.grab_set()
        
        # Center dialog
        dialog.update_idletasks()
        width = dialog.winfo_width()
        height = dialog.winfo_height()
        x = (dialog.winfo_screenwidth() // 2) - (width // 2)
        y = (dialog.winfo_screenheight() // 2) - (height // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        
        # Username input
        ctk.CTkLabel(dialog, text="Enter username:").pack(pady=10)
        username_entry = ctk.CTkEntry(dialog)
        username_entry.pack(pady=5, padx=20, fill="x")
        username_entry.focus()
        
        def on_login():
            username = username_entry.get().strip()
            if self.client.connect(username):
                dialog.destroy()
            else:
                messagebox.showerror("Error", "Failed to connect. Please try again.")
        
        # Login button
        login_button = ctk.CTkButton(dialog, text="Login", command=on_login)
        login_button.pack(pady=10)
        
        # Bind Enter key
        username_entry.bind("<Return>", lambda e: on_login())
    
    def _on_send_message(self, event=None):
        """Handle send message button click or Enter key press."""
        message = self.message_input.get().strip()
        if message and self.client.send_message(message):
            self.message_input.delete(0, "end")
    
    def _on_message(self, message: Message):
        """Handle incoming chat message."""
        formatted = format_message(message)
        self.chat_display.insert("end", formatted + "\n")
        self.chat_display.see("end")
    
    def _on_status(self, status: str):
        """Handle status update."""
        try:
            # Update status bar
            self.status_bar.configure(text=status)
            
            # Add status message to chat display
            if hasattr(self, 'chat_display'):
                self.chat_display.insert("end", f"*** {status} ***\n")
                self.chat_display.see("end")
            
            # Handle user join/leave status
            status_lower = status.lower()
            if "joined" in status_lower:
                # Extract username from status message (e.g., "User 'john' joined")
                try:
                    username = status.split("'")[1]  # Get username between quotes
                    if username not in self.connected_users:
                        self.connected_users.append(username)
                        self.connected_users.sort()  # Keep list sorted
                        print(f"User joined: {username}")
                        print(f"Updated connected users: {self.connected_users}")
                        self._update_user_list()
                except IndexError:
                    print(f"Could not parse username from status: {status}")
                    
            elif "left" in status_lower:
                # Extract username from status message (e.g., "User 'john' left")
                try:
                    username = status.split("'")[1]  # Get username between quotes
                    if username in self.connected_users:
                        self.connected_users.remove(username)
                        print(f"User left: {username}")
                        print(f"Updated connected users: {self.connected_users}")
                        self._update_user_list()
                except IndexError:
                    print(f"Could not parse username from status: {status}")
            
        except Exception as e:
            print(f"Error handling status update: {e}")
    
    def on_topology_update(self, topology: Dict[str, Set[str]]):
        """Handle network topology update."""
        try:
            # Update connected users list with all users from topology
            if topology:
                # Get all users from topology, but skip 'connections' key if present
                all_users = set()
                for user, connections in topology.items():
                    if user == "connections":
                        continue
                    all_users.add(user)
                    all_users.update([u for u in connections if u != "connections"])
                # Update the connected users list
                self.connected_users = sorted(list(all_users))
                # --- DEBUG: Print current user and connected users ---
                print(f"[TOPOLOGY] Current user: {self.client.username}")
                print(f"[TOPOLOGY] Connected users: {self.connected_users}")
                # --- END DEBUG ---
                # Update user list display
                self._update_user_list()
                # Update topology visualization
                self._update_topology_graph(topology)
        except Exception as e:
            print(f"Error in topology update: {e}")
    
    def _update_topology_graph(self, topology: Dict[str, Set[str]]):
        """Update the network topology visualization."""
        try:
            # Clear previous graph
            if not self.topology_canvas:
                return
                
            self.topology_canvas.delete("all")
            
            if not topology:
                return
            
            # Create graph
            G = nx.Graph()
            
            # Add nodes and edges
            for user, connections in topology.items():
                G.add_node(user)
                for connected_user in connections:
                    if connected_user in topology:
                        G.add_edge(user, connected_user)
            
            if not G.nodes():
                return
            
            # Create figure with specific size and DPI
            fig, ax = plt.subplots(figsize=(6, 6), dpi=100)
            
            # Use spring layout with adjusted parameters
            pos = nx.spring_layout(G, k=2, iterations=100)
            
            # Draw nodes
            nx.draw_networkx_nodes(G, pos, ax=ax,
                                 node_color='#1f538d',
                                 node_size=3000,
                                 alpha=0.9)
            
            # Draw edges
            nx.draw_networkx_edges(G, pos, ax=ax,
                                 edge_color='gray',
                                 width=2,
                                 alpha=0.7)
            
            # Draw labels
            nx.draw_networkx_labels(G, pos, ax=ax,
                                  font_size=10,
                                  font_weight='bold',
                                  font_color='white')
            
            # Remove axis and set background
            ax.set_axis_off()
            fig.patch.set_facecolor('#1a1a1a')
            ax.set_facecolor('#1a1a1a')
            
            # Adjust layout
            plt.tight_layout(pad=0.5)
            
            # Convert to tkinter canvas
            if self.current_canvas:
                self.current_canvas.get_tk_widget().destroy()
            
            self.current_canvas = FigureCanvasTkAgg(fig, master=self.topology_canvas)
            self.current_canvas.draw()
            
            # Get the tkinter canvas and place it
            canvas_widget = self.current_canvas.get_tk_widget()
            canvas_widget.place(relwidth=1, relheight=1)
            
            # Clean up
            plt.close(fig)
            
            print(f"Topology graph updated with {len(G.nodes())} nodes and {len(G.edges())} edges")
            
        except Exception as e:
            print(f"Error updating topology graph: {e}")
    
    def start(self):
        """Start the GUI main loop."""
        self.window.mainloop()
    
    def stop(self):
        """Stop the GUI and clean up."""
        self.window.quit()
        self.window.destroy() 