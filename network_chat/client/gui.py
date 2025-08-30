"""
GUI implementation for the chat client using customtkinter.
"""

import tkinter as tk
from tkinter import messagebox, Text, Scrollbar, filedialog
import customtkinter as ctk
from typing import Dict, Set, Optional, List
import json
import networkx as nx
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from datetime import datetime
from time import time
import os
from PIL import Image, ImageTk, ImageDraw, ImageEnhance, ImageFont
import base64
import glob
import pygame

from ..common.message import Message, MessageType
from ..common.utils import format_message

# Modern color scheme
COLORS = {
    'bg_dark': '#1E1E1E',
    'bg_medium': '#2D2D2D',
    'bg_light': '#363636',
    'accent': '#7289DA',  # Discord-like blue
    'accent_hover': '#5B6EAE',
    'text': '#FFFFFF',
    'text_secondary': '#B9BBBE',
    'success': '#43B581',
    'error': '#F04747',
    'message_bg': '#40444B',
    'message_self_bg': '#7289DA',
    'message_self_text': '#FFFFFF',
    'message_other_bg': '#40444B',
    'message_other_text': '#FFFFFF',
    'node_color': '#7289DA',
    'edge_color': '#40444B'
}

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
        self.connected_users: List[str] = []
        self.user_list = None
        self.user_list_scrollbar = None
        self.topology_canvas = None
        self.current_canvas = None
        self.user_list_tags = {}
        self.recent_message_ids = set()
        self.user_statuses: Dict[str, str] = {}  # Kullanıcı adı -> durum
        self.user_avatars: Dict[str, str] = {}  # Kullanıcı adı -> avatar base64
        
        # Resim önizleme için değişkenler
        self.selected_image_b64 = None
        self.selected_image_preview = None
        
        # Register callbacks
        self.client.register_message_callback(self._on_message)
        self.client.register_status_callback(self._on_status)
        self.client.register_topology_callback(self._on_topology_update)
        self.client.register_channel_callback(self._on_channel_update)
        self.client.register_channel_message_callback(self._on_channel_message)
        
        # Create main window
        self.window = ctk.CTk()
        self.window.title("VoXLy")
        self.window.geometry("1200x800")
        self.window.configure(fg_color=COLORS['bg_dark'])
        
        # Configure grid
        self.window.grid_columnconfigure(0, weight=1)
        self.window.grid_columnconfigure(1, weight=3)
        self.window.grid_rowconfigure(0, weight=1)
        
        # Create widgets
        self._create_widgets()
        self._create_volume_control()
        
        # Set theme
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        
        # Start periodic updates
        self._schedule_updates()
        
        self.volume = 1.0  # Varsayılan ses seviyesi (tam ses)
        self.volume_popup = None
    
    def _schedule_updates(self):
        """Schedule periodic updates for the GUI."""
        try:
            # Update user list
            self._update_user_list()
            
            # Update channel list
            self._update_channel_list()
            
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
        if not self.user_list:
            return
        try:
            if not self.client.connected:
                return
            self.user_list.config(state="normal")
            self.user_list.delete("1.0", "end")
            my_status = self.status_var.get() if hasattr(self, 'status_var') else "Çevrimiçi"
            my_status_color = self.status_colors[my_status] if hasattr(self, 'status_colors') and my_status in self.status_colors else COLORS['success']
            if self.client.username:
                self.user_list.insert("end", f"● ", "self_dot")
                self.user_list.insert("end", f"{self.client.username} (You)\n", "self")
            for username in sorted(self.connected_users):
                if username != self.client.username:
                    status = self.user_statuses.get(username, "Çevrimiçi")
                    color = self.status_colors.get(status, COLORS['success'])
                    tag_name = f"dot_{username}"
                    self.user_list.insert("end", f"● ", tag_name)
                    self.user_list.insert("end", f"{username}\n", "other")
                    self.user_list.tag_configure(tag_name, foreground=color)
            self.user_list.config(state="disabled")
            self.user_list.tag_configure("self_dot", foreground=my_status_color)
            self.user_list.tag_configure("other_dot", foreground=COLORS['text_secondary'])
            self.user_list.tag_configure("self", foreground=COLORS['accent'])
            self.user_list.tag_configure("other", foreground=COLORS['text'])
            if hasattr(self, 'name_label'):
                self.name_label.configure(text=self.client.username if self.client.username else "Kullanıcı")
        except Exception as e:
            print(f"Error updating user list: {e}")
    
    def _create_widgets(self):
        """Create and arrange GUI widgets."""
        # Left panel (user list, topology, user card)
        left_panel = ctk.CTkFrame(self.window, fg_color=COLORS['bg_medium'], corner_radius=0)
        left_panel.grid(row=0, column=0, padx=0, pady=0, sticky="nsew")
        left_panel.grid_columnconfigure(0, weight=1)
        left_panel.grid_rowconfigure(0, weight=0)  # User list
        left_panel.grid_rowconfigure(1, weight=0)  # Channel list
        left_panel.grid_rowconfigure(2, weight=1)  # Topology
        left_panel.grid_rowconfigure(3, weight=0)  # User card (bottom)

        # User list frame (sol üst)
        user_frame = ctk.CTkFrame(left_panel, fg_color="#232428", corner_radius=0)
        user_frame.grid(row=0, column=0, padx=0, pady=(0, 0), sticky="ew")
        user_frame.grid_columnconfigure(0, weight=1)

        user_label = ctk.CTkLabel(user_frame, 
                                text="Connected Users", 
                                font=("Segoe UI", 14, "bold"),
                                text_color=COLORS['accent'],
                                fg_color="#232428")
        user_label.pack(padx=20, pady=(16, 8), anchor="w")

        # Kullanıcı listesi
        text_frame = ctk.CTkFrame(user_frame, fg_color="#232428", corner_radius=0)
        text_frame.pack(fill="x", padx=10, pady=(0, 10))
        text_frame.grid_columnconfigure(0, weight=1)
        text_frame.grid_rowconfigure(0, weight=1)
        # Modern koyu scrollbar
        style = "TScrollbar"
        try:
            from tkinter import ttk
            s = ttk.Style()
            s.theme_use('clam')
            s.configure(style, background="#18191C", troughcolor="#232428", bordercolor="#232428", arrowcolor="#7289DA", relief="flat", gripcount=0, borderwidth=0, lightcolor="#232428", darkcolor="#232428")
        except Exception:
            pass
        self.user_list_scrollbar = Scrollbar(text_frame, bg="#18191C", troughcolor="#232428", highlightthickness=0, bd=0, relief="flat")
        self.user_list_scrollbar.grid(row=0, column=1, sticky="ns")
        self.user_list = Text(text_frame,
                            height=8,
                            width=25,
                            yscrollcommand=self.user_list_scrollbar.set,
                            bg="#232428",
                            fg=COLORS['text'],
                            font=("Segoe UI", 12),
                            relief="flat",
                            highlightthickness=0,
                            borderwidth=0,
                            padx=10,
                            pady=5)
        self.user_list.grid(row=0, column=0, sticky="nsew")
        self.user_list_scrollbar.config(command=self.user_list.yview)
        self.user_list.tag_configure("self", foreground=COLORS['accent'])
        self.user_list.tag_configure("other", foreground=COLORS['text'])
        self.user_list.config(state="disabled")

        # Channel list frame (sol orta üst)
        channel_frame = ctk.CTkFrame(left_panel, fg_color="#232428", corner_radius=0)
        channel_frame.grid(row=1, column=0, padx=0, pady=(0, 0), sticky="ew")
        channel_frame.grid_columnconfigure(0, weight=1)

        channel_label = ctk.CTkLabel(channel_frame, 
                                   text="Channels", 
                                   font=("Segoe UI", 14, "bold"),
                                   text_color=COLORS['accent'],
                                   fg_color="#232428")
        channel_label.pack(padx=20, pady=(16, 8), anchor="w")

        # Kanal listesi için scrollable frame
        self.channel_scroll_frame = ctk.CTkScrollableFrame(channel_frame, fg_color="#232428", height=220)
        self.channel_scroll_frame.pack(fill="x", padx=10, pady=(0, 10))

        # Channel buttons
        channel_buttons_frame = ctk.CTkFrame(channel_frame, fg_color="transparent")
        channel_buttons_frame.pack(fill="x", padx=10, pady=(0, 10))
        self.create_channel_button = ctk.CTkButton(
            channel_buttons_frame,
            text="Create Channel",
            width=80,
            height=28,
            fg_color=COLORS['accent'],
            hover_color=COLORS['accent_hover'],
            command=self._show_create_channel_dialog
        )
        self.create_channel_button.pack(side="left", padx=(0, 5))
        self.join_channel_button = ctk.CTkButton(
            channel_buttons_frame,
            text="Join Channel",
            width=80,
            height=28,
            fg_color=COLORS['accent'],
            hover_color=COLORS['accent_hover'],
            command=self._show_join_channel_dialog
        )
        self.join_channel_button.pack(side="left", padx=(5, 0))
        # Leave butonu scrollable frame altında
        self.leave_channel_button = ctk.CTkButton(
            channel_frame,
            text="Leave",
            width=80,
            height=28,
            fg_color=COLORS['error'],
            hover_color="#a83232",
            command=self._leave_selected_channel
        )
        self.leave_channel_button.pack(pady=(0, 5))
        self.leave_channel_button.pack_forget()  # Başlangıçta gizli

        # Topology frame (sol orta)
        topology_frame = ctk.CTkFrame(left_panel, fg_color="#232428", corner_radius=0, border_width=2, border_color="#18191C")
        topology_frame.grid(row=2, column=0, padx=0, pady=0, sticky="nsew")
        topology_frame.grid_columnconfigure(0, weight=1)
        topology_frame.grid_rowconfigure(1, weight=1)
        topology_label = ctk.CTkLabel(topology_frame, 
                                    text="Network Topology", 
                                    font=("Segoe UI", 14, "bold"),
                                    text_color=COLORS['accent'],
                                    fg_color="#232428")
        topology_label.grid(row=0, column=0, padx=20, pady=(10, 0), sticky="w")
        self.topology_canvas = ctk.CTkCanvas(topology_frame, 
                                           bg="#232428", 
                                           width=200, 
                                           height=200,
                                           highlightthickness=0,
                                           bd=0)
        self.topology_canvas.grid(row=1, column=0, padx=10, pady=10, sticky="nsew")

        # Kullanıcı kartı (sol alt)
        user_card = ctk.CTkFrame(left_panel, fg_color="#18191C", corner_radius=0)
        user_card.grid(row=3, column=0, padx=0, pady=(0, 0), sticky="ew")
        user_card.grid_columnconfigure(1, weight=1)
        user_card.grid_rowconfigure(0, weight=1)
        # Kullanıcı adı ve durum
        name_status_frame = ctk.CTkFrame(user_card, fg_color="transparent")
        name_status_frame.grid(row=0, column=1, sticky="w", pady=18)
        self.name_label = ctk.CTkLabel(name_status_frame, text=self.client.username if self.client.username else "Kullanıcı", font=("Segoe UI", 16, "bold"), text_color=COLORS['text'])
        self.name_label.pack(anchor="w")
        # Durum seçici (Discord tarzı)
        status_frame = ctk.CTkFrame(name_status_frame, fg_color="transparent")
        status_frame.pack(anchor="w", pady=(4,0))
        self.status_var = tk.StringVar(value="Çevrimiçi")
        self.status_colors = {
            "Çevrimiçi": COLORS['success'],
            "Rahatsız Etmeyin": COLORS['error'],
            "Görünmez": COLORS['text_secondary'],
            "Boşta": "#FAA61A"  # Sarı
        }
        self.status_dot = ctk.CTkLabel(status_frame, text="●", font=("Segoe UI", 20), text_color=self.status_colors[self.status_var.get()])
        self.status_dot.pack(side="left", padx=(0, 4))
        # Şeffaf, modern durum barı
        self.status_menu = ctk.CTkOptionMenu(
            status_frame,
            variable=self.status_var,
            values=["Çevrimiçi", "Rahatsız Etmeyin", "Görünmez", "Boşta"],
            width=110,
            fg_color="#232428",
            button_color="#232428",
            button_hover_color="#232428",
            dropdown_fg_color="#232428",
            dropdown_hover_color="#313338",
            text_color=COLORS['text'],
            command=self._on_status_change
        )
        self.status_menu.pack(side="left", padx=(0, 0))

        # Yeni profil fotoğrafı alanı (yuvarlak, ortalanmış)
        self.avatar_img = None
        self.avatar_path = None
        avatar_frame = ctk.CTkFrame(user_card, width=64, height=64, fg_color="transparent")
        avatar_frame.grid(row=0, column=0, padx=(20, 10), pady=10, sticky="n")
        avatar_frame.grid_propagate(False)
        self.avatar_canvas = ctk.CTkCanvas(avatar_frame, width=64, height=64, bg="#18191C", highlightthickness=0, bd=0)
        self.avatar_canvas.place(relx=0.5, rely=0.5, anchor="center")
        self._draw_avatar_circle()
        self.avatar_canvas.bind("<Enter>", lambda e: self._avatar_circle_hover_on())
        self.avatar_canvas.bind("<Leave>", lambda e: self._avatar_circle_hover_off())
        self.avatar_canvas.bind("<Button-1>", lambda e: self._upload_avatar())
        self.avatar_overlay = self.avatar_canvas.create_oval(0, 0, 64, 64, fill="", outline="")
        self.avatar_overlay_text = self.avatar_canvas.create_text(32, 32, text="", fill="", font=("Segoe UI", 11, "bold"))

        # Sağ panel (Discord tarzı sohbet)
        self.right_frame = ctk.CTkFrame(self.window, corner_radius=0, fg_color="#313338")
        self.right_frame.grid(row=0, column=1, sticky="nsew")
        self.right_frame.grid_rowconfigure(1, weight=1)
        self.right_frame.grid_columnconfigure(0, weight=1)

        # Channel header with current channel info
        self.channel_header = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        self.channel_header.grid(row=0, column=0, padx=20, pady=(10, 0), sticky="ew")
        
        self.current_channel_label = ctk.CTkLabel(self.channel_header, 
                                                text="# general", 
                                                font=ctk.CTkFont(size=20, weight="bold"), 
                                                anchor="w",
                                                text_color=COLORS['text'])
        self.current_channel_label.pack(side="left")
        
        # Channel info (encryption status, member count)
        self.channel_info_label = ctk.CTkLabel(self.channel_header,
                                             text="🔒 Encrypted • 0 members",
                                             font=ctk.CTkFont(size=12),
                                             text_color=COLORS['text_secondary'])
        self.channel_info_label.pack(side="right")

        # Discord tarzı mesajlar için bir frame
        self.messages_canvas = ctk.CTkCanvas(self.right_frame, bg="#313338", highlightthickness=0)
        self.messages_canvas.grid(row=1, column=0, padx=20, pady=10, sticky="nsew")
        self.messages_frame = ctk.CTkFrame(self.messages_canvas, fg_color="#313338")
        self.messages_window = self.messages_canvas.create_window((0, 0), window=self.messages_frame, anchor="nw")
        self.messages_frame.bind("<Configure>", lambda e: self.messages_canvas.configure(scrollregion=self.messages_canvas.bbox("all")))
        self.messages_canvas.bind_all("<MouseWheel>", lambda e: self.messages_canvas.yview_scroll(int(-1*(e.delta/120)), "units"))
        self.messages_canvas.configure(yscrollcommand=lambda *args: None)

        # Mesaj kutusu ve butonlar (Discord tarzı, sade)
        input_container = ctk.CTkFrame(self.right_frame, corner_radius=8, fg_color="transparent")
        input_container.grid(row=2, column=0, padx=20, pady=(10, 20), sticky="ew")
        input_container.grid_columnconfigure(0, weight=1)

        # Önizleme frame'i
        self.preview_frame = ctk.CTkFrame(input_container, fg_color="transparent")
        self.preview_frame.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        
        # Önizleme label ve çarpı butonu
        self.image_preview_label = ctk.CTkLabel(self.preview_frame, text="", image=None, width=80, height=80)
        self.image_preview_label.pack(side="left")
        
        self.remove_image_button = ctk.CTkButton(
            self.preview_frame, 
            text="✕", 
            width=28, 
            height=28, 
            fg_color="#232428", 
            hover_color="#36393F", 
            text_color="#fff", 
            font=("Segoe UI", 16, "bold"), 
            command=self._remove_selected_image
        )
        self.remove_image_button.pack(side="left", padx=(6,0))
        
        # Başlangıçta önizleme frame'ini gizle
        self.preview_frame.grid_remove()
        
        # Input alanı ve diğer butonlar
        self.input_area = ctk.CTkEntry(input_container, placeholder_text="Message #general", height=40)
        self.input_area.grid(row=1, column=0, sticky="ew")
        self.input_area.bind("<Return>", self._on_send_message)
        self.send_button = ctk.CTkButton(input_container, text="Send", width=80, height=40, command=self._on_send_message)
        self.send_button.grid(row=1, column=1, padx=(10, 0))
        # Emoji ve resim ikonları en sağda
        iconbar = ctk.CTkFrame(input_container, fg_color="#232428", corner_radius=12)
        iconbar.grid(row=1, column=2, padx=(10,0), pady=0, sticky="e")
        # self.emoji_button = ctk.CTkButton(iconbar, text="😊", width=36, height=36, fg_color="transparent", hover_color="#36393F", command=self._open_emoji_picker)
        # self.emoji_button.pack(side='left', padx=2, pady=2)
        self.image_button = ctk.CTkButton(iconbar, text="🖼️", width=36, height=36, fg_color="transparent", hover_color="#36393F", command=self._select_image)
        self.image_button.pack(side='left', padx=2, pady=2)
        
        # Login dialog
        self._show_login_dialog()
    
    def _show_login_dialog(self):
        """Show login dialog to get username."""
        dialog = ctk.CTkToplevel(self.window)
        dialog.title("Login")
        dialog.geometry("400x250")
        dialog.transient(self.window)
        dialog.grab_set()
        dialog.configure(fg_color=COLORS['bg_dark'])
        
        # Center dialog
        dialog.update_idletasks()
        width = dialog.winfo_width()
        height = dialog.winfo_height()
        x = (dialog.winfo_screenwidth() // 2) - (width // 2)
        y = (dialog.winfo_screenheight() // 2) - (height // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        
        # Create a frame for better styling
        frame = ctk.CTkFrame(dialog, fg_color=COLORS['bg_medium'], corner_radius=15)
        frame.pack(padx=20, pady=20, fill="both", expand=True)
        
        # Title
        title = ctk.CTkLabel(frame,
                           text="Welcome to VoXLy",
                           font=("Segoe UI", 20, "bold"),
                           text_color=COLORS['text'])
        title.pack(pady=(20, 10))
        
        # Username input
        username_label = ctk.CTkLabel(frame,
                                    text="Enter your username:",
                                    font=("Segoe UI", 12),
                                    text_color=COLORS['text_secondary'])
        username_label.pack(pady=(10, 5))
        
        username_entry = ctk.CTkEntry(frame,
                                    font=("Segoe UI", 12),
                                    fg_color=COLORS['bg_light'],
                                    text_color=COLORS['text'],
                                    border_color=COLORS['accent'],
                                    corner_radius=10,
                                    height=40)
        username_entry.pack(pady=10, padx=40, fill="x")
        username_entry.focus()
        
        def on_login():
            username = username_entry.get().strip()
            if username:
                if self.client.connect(username):
                    dialog.destroy()
                else:
                    messagebox.showerror("Error", "Failed to connect. Please try again.")
            else:
                messagebox.showerror("Error", "Username cannot be empty.")
        
        # Login button
        login_button = ctk.CTkButton(frame,
                                   text="Login",
                                   command=on_login,
                                   font=("Segoe UI", 12, "bold"),
                                   fg_color=COLORS['accent'],
                                   hover_color=COLORS['accent_hover'],
                                   corner_radius=10,
                                   height=40)
        login_button.pack(pady=20, padx=40, fill="x")
        
        # Bind Enter key
        username_entry.bind("<Return>", lambda e: on_login())
    
    def _on_send_message(self, event=None):
        message = self.input_area.get().strip()
        if self.selected_image_b64:
            if message:
                self.client.send_message(f"[image]{self.selected_image_b64}\n{message}")
            else:
                self.client.send_message(f"[image]{self.selected_image_b64}")
            self.selected_image_b64 = None
            self.selected_image_preview = None
            for widget in self.preview_frame.winfo_children():
                widget.destroy()
            self.preview_frame.grid_remove()
        elif message:
            self.client.send_message(message)
        self.input_area.delete(0, "end")
    
    def _on_message(self, message: Message):
        """Handle incoming chat message."""
        # HISTORY mesajı ise geçmişi sırayla ekle
        if message.msg_type == MessageType.HISTORY:
            try:
                history = json.loads(message.content)
                for msg_json in history:
                    msg = Message.from_json(msg_json)
                    if hasattr(msg, 'msg_id') and msg.msg_id in self.recent_message_ids:
                        continue
                    timestamp = datetime.now().strftime("%H:%M")
                    is_self = msg.sender == self.client.username
                    self._add_message_bubble(msg, is_self, timestamp)
            except Exception as e:
                print(f"Error parsing history: {e}")
            return
        if hasattr(message, 'msg_id') and message.msg_id in self.recent_message_ids:
            self.recent_message_ids.remove(message.msg_id)
            return
        timestamp = datetime.now().strftime("%H:%M")
        is_self = message.sender == self.client.username
        self._add_message_bubble(message, is_self, timestamp)
        # Eğer mesajı gönderen kendimiz değilsek bildirim sesi çal
        if message.sender != self.client.username:
            # Eğer kendi durumun "Rahatsız Etmeyin" ise bildirim sesi çalma
            if hasattr(self, 'status_var') and self.status_var.get() == "Rahatsız Etmeyin":
                return
            print(f"play_notify_sound çağrılıyor! sender={message.sender}, self={self.client.username}")
            self.play_notify_sound()
    
    def _on_status(self, status: str):
        """Handle status update."""
        try:
            status_lower = status.lower()
            if "joined" in status_lower:
                try:
                    username = status.split("'")[1]
                    if username not in self.connected_users:
                        self.connected_users.append(username)
                        self.connected_users.sort()
                        self._update_user_list()
                except IndexError:
                    print(f"Could not parse username from status: {status}")
            elif "left" in status_lower:
                try:
                    username = status.split("'")[1]
                    if username in self.connected_users:
                        self.connected_users.remove(username)
                        if username in self.user_statuses:
                            del self.user_statuses[username]
                        self._update_user_list()
                except IndexError:
                    print(f"Could not parse username from status: {status}")
            else:
                # Durum güncellemesi ise
                try:
                    username = status.split("'")[1]
                    durum = status.split(" ")[-1]
                    self.user_statuses[username] = durum
                    self._update_user_list()
                except Exception:
                    pass
        except Exception as e:
            print(f"Error handling status update: {e}")
    
    def _on_topology_update(self, topology: Dict[str, dict]):
        """Handle network topology update."""
        try:
            if topology:
                all_users = set()
                # Avatarları güncelle
                self.user_avatars = {}
                for user, info in topology.items():
                    if user == "connections":
                        continue
                    all_users.add(user)
                    if isinstance(info, dict):
                        self.user_statuses[user] = info.get("status", "Çevrimiçi")
                        avatar_b64 = info.get("avatar")
                        if avatar_b64:
                            self.user_avatars[user] = avatar_b64
                        all_users.update([u for u in info.get("connections", []) if u != "connections"])
                    else:
                        all_users.update([u for u in info if u != "connections"])
                self.connected_users = sorted(list(all_users))
                self._update_user_list()
                self._update_topology_graph(topology)
        except Exception as e:
            print(f"Error in topology update: {e}")
    
    def _update_topology_graph(self, topology: Dict[str, Set[str]]):
        """Update the network topology visualization."""
        try:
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
            
            # Her kullanıcı için status'a göre renk ata
            node_colors = []
            for user in G.nodes():
                status = self.user_statuses.get(user, "Çevrimiçi")
                if status == "Çevrimiçi":
                    node_colors.append(COLORS['success'])  # Yeşil
                elif status == "Boşta":
                    node_colors.append("#FAA61A")  # Sarı
                elif status == "Rahatsız Etmeyin":
                    node_colors.append(COLORS['error'])  # Kırmızı
                elif status == "Görünmez":
                    node_colors.append(COLORS['text_secondary'])  # Gri
                else:
                    node_colors.append(COLORS['node_color'])  # Default
            
            # Create figure with specific size and DPI
            fig, ax = plt.subplots(figsize=(6, 6), dpi=100)
            
            # Use spring layout with adjusted parameters
            pos = nx.spring_layout(G, k=2, iterations=100)
            
            # Draw nodes with modern style
            nx.draw_networkx_nodes(G, pos, ax=ax,
                                 node_color=node_colors,
                                 node_size=3000,
                                 alpha=0.9,
                                 edgecolors=COLORS['bg_light'],
                                 linewidths=2)
            
            # Draw edges with modern style
            nx.draw_networkx_edges(G, pos, ax=ax,
                                 edge_color=COLORS['edge_color'],
                                 width=2,
                                 alpha=0.7,
                                 style='solid')
            
            # Draw labels with modern style
            nx.draw_networkx_labels(G, pos, ax=ax,
                                  font_size=10,
                                  font_weight='bold',
                                  font_color=COLORS['text'],
                                  font_family='Segoe UI')
            
            # Remove axis and set background
            ax.set_axis_off()
            fig.patch.set_facecolor(COLORS['bg_light'])
            ax.set_facecolor(COLORS['bg_light'])
            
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
            
        except Exception as e:
            print(f"Error updating topology graph: {e}")
    
    def _draw_avatar_circle(self):
        self.avatar_canvas.delete("avatar")
        if self.avatar_path:
            img = Image.open(self.avatar_path).convert("RGBA")
            # Kareye kırp
            min_side = min(img.width, img.height)
            left = (img.width - min_side) // 2
            top = (img.height - min_side) // 2
            right = left + min_side
            bottom = top + min_side
            img = img.crop((left, top, right, bottom)).resize((64, 64), Image.Resampling.LANCZOS)
            # Yuvarlak maske uygula
            mask = Image.new('L', (64, 64), 0)
            draw = ImageDraw.Draw(mask)
            draw.ellipse((0, 0, 64, 64), fill=255)
            img.putalpha(mask)
            self.avatar_img = ImageTk.PhotoImage(img)
            self.avatar_canvas.create_image(32, 32, image=self.avatar_img, tags="avatar")
        else:
            self.avatar_canvas.create_oval(0, 0, 64, 64, fill="#8F5FE8", outline="", tags="avatar")
            text = self.client.username[0].upper() if self.client.username else "-"
            self.avatar_canvas.create_text(32, 32, text=text, fill="#fff", font=("Segoe UI", 24, "bold"), tags="avatar")
    
    def _avatar_circle_hover_on(self):
        self.avatar_canvas.itemconfig(self.avatar_overlay, fill="#00000080")
        self.avatar_canvas.itemconfig(self.avatar_overlay_text, text="Düzenle", fill="#fff")
    def _avatar_circle_hover_off(self):
        self.avatar_canvas.itemconfig(self.avatar_overlay, fill="")
        self.avatar_canvas.itemconfig(self.avatar_overlay_text, text="", fill="")
    
    def _upload_avatar(self):
        try:
            file_path = filedialog.askopenfilename(title="Avatar Seç", filetypes=[("Image Files", "*.png;*.jpg;*.jpeg;*.gif")])
            if file_path:
                try:
                    img = Image.open(file_path)
                    img.verify()
                except Exception:
                    messagebox.showerror("Hata", "Geçersiz veya bozuk bir resim dosyası seçtiniz.")
                    return
                self.avatar_path = file_path
                self._draw_avatar_circle()
        except Exception as e:
            messagebox.showerror("Hata", f"Avatar yüklenirken hata oluştu: {e}")
    
    def _on_status_change(self, value):
        # Durum değişince renkli nokta ve yazı güncellensin
        self.status_dot.configure(text_color=self.status_colors.get(value, COLORS['success']))
        # Sunucuya yeni durumu bildir
        if self.client and hasattr(self.client, "update_status"):
            self.client.update_status(value)
    
    def start(self):
        """Start the GUI main loop."""
        self.window.mainloop()
    
    def stop(self):
        """Stop the GUI and clean up."""
        self.window.quit()
        self.window.destroy()

    def _add_message_bubble(self, message, is_self, timestamp):
        bubble_fg = '#2B2D31'
        bubble = ctk.CTkFrame(self.messages_frame, fg_color=bubble_fg, corner_radius=16)
        bubble.pack(fill='x', expand=True, pady=8, padx=0)
        row = ctk.CTkFrame(bubble, fg_color='transparent')
        row.pack(fill='x', padx=16, pady=10)
        avatar_canvas = ctk.CTkCanvas(row, width=32, height=32, bg=bubble_fg, highlightthickness=0, bd=0)
        avatar_canvas.pack(side='left', padx=(0, 12), pady=0)
        self._draw_message_avatar(avatar_canvas, message)
        text_col = ctk.CTkFrame(row, fg_color='transparent')
        text_col.pack(side='left', fill='x', expand=True)
        top_row = ctk.CTkFrame(text_col, fg_color='transparent')
        top_row.pack(fill='x')
        name_label = ctk.CTkLabel(top_row, text=message.sender, font=("Segoe UI", 11, "bold"), text_color=COLORS['accent'] if is_self else COLORS['text_secondary'])
        name_label.pack(side='left', anchor='w')
        time_label = ctk.CTkLabel(top_row, text=timestamp, font=("Segoe UI", 9), text_color=COLORS['text_secondary'])
        time_label.pack(side='right', anchor='e')
        # Resim mesajı ise üstte göster
        if message.content.startswith('[image]'):
            import base64
            from io import BytesIO
            img_b64, *rest = message.content[7:].split('\n', 1)
            try:
                img_data = base64.b64decode(img_b64)
                from PIL import Image, ImageTk
                img = Image.open(BytesIO(img_data)).resize((120, 120))
                tkimg = ImageTk.PhotoImage(img)
                img_label = ctk.CTkLabel(text_col, image=tkimg, text="")
                img_label.image = tkimg
                img_label.pack(anchor='w', pady=(4, 4))
                # --- BÜYÜK ÖNİZLEME ---
                img_label.bind("<Button-1>", lambda e, img_data=img_data: self._show_image_popup(img_data))
            except Exception:
                pass
            # Altına metin varsa onu da göster
            if rest and rest[0].strip():
                content_label = ctk.CTkLabel(text_col, text=rest[0], font=("Segoe UI", 13), text_color=COLORS['message_self_text'] if is_self else COLORS['message_other_text'], wraplength=800, justify='left', anchor='w')
                content_label.pack(fill='x', pady=(2,0), anchor='w')
        else:
            content_label = ctk.CTkLabel(text_col, text=message.content, font=("Segoe UI", 13), text_color=COLORS['message_self_text'] if is_self else COLORS['message_other_text'], wraplength=800, justify='left', anchor='w')
            content_label.pack(fill='x', pady=(2,0), anchor='w')

    def _draw_message_avatar(self, canvas, message):
        # Küçük yuvarlak avatar (32x32)
        import base64
        from io import BytesIO
        from PIL import Image, ImageTk, ImageDraw
        avatar_b64 = None
        if message.sender == self.client.username and hasattr(self, 'avatar_path') and self.avatar_path:
            # Kendi avatarını dosyadan göster
            img = Image.open(self.avatar_path).convert("RGBA")
        elif message.sender in self.user_avatars and self.user_avatars[message.sender]:
            # Diğer kullanıcının avatarı varsa base64'ten göster
            try:
                img_data = base64.b64decode(self.user_avatars[message.sender])
                img = Image.open(BytesIO(img_data)).convert("RGBA")
            except Exception:
                img = None
        else:
            img = None
        if img is not None:
            min_side = min(img.width, img.height)
            left = (img.width - min_side) // 2
            top = (img.height - min_side) // 2
            right = left + min_side
            bottom = top + min_side
            img = img.crop((left, top, right, bottom)).resize((32, 32), Image.Resampling.LANCZOS)
            mask = Image.new('L', (32, 32), 0)
            draw = ImageDraw.Draw(mask)
            draw.ellipse((0, 0, 32, 32), fill=255)
            img.putalpha(mask)
            tkimg = ImageTk.PhotoImage(img)
            canvas.create_image(16, 16, image=tkimg)
            canvas.image = tkimg  # Referans tut
        else:
            canvas.create_oval(0, 0, 32, 32, fill="#8F5FE8", outline="")
            text = message.sender[0].upper() if message.sender else "-"
            canvas.create_text(16, 16, text=text, fill="#fff", font=("Segoe UI", 13, "bold"))

    def _avatar_hover_on(self):
        self.avatar_bg.configure(fg_color="#8F5FE8")
        self.avatar_hover_overlay.lift()
    def _avatar_hover_off(self):
        self.avatar_bg.configure(fg_color="#6C3DD1")
        self.avatar_hover_overlay.lower()

    def _select_image(self):
        """Allow user to select an image to send."""
        file_path = filedialog.askopenfilename(title="Resim Seç", filetypes=[("Image Files", "*.png;*.jpg;*.jpeg;*.gif")])
        if file_path:
            try:
                with open(file_path, "rb") as f:
                    import base64
                    img_b64 = base64.b64encode(f.read()).decode("utf-8")
                from PIL import Image, ImageTk
                img = Image.open(file_path).resize((80, 80))
                tkimg = ImageTk.PhotoImage(img)
                self.selected_image_b64 = img_b64
                self.selected_image_preview = tkimg

                # Önizleme frame'ini temizle
                for widget in self.preview_frame.winfo_children():
                    widget.destroy()

                # Yeni label ve çarpı butonu oluştur
                label = ctk.CTkLabel(self.preview_frame, image=tkimg, text="", width=80, height=80)
                label.image = tkimg  # Referans tut
                label.pack(side="left")
                remove_btn = ctk.CTkButton(
                    self.preview_frame, text="✕", width=28, height=28,
                    fg_color="#232428", hover_color="#36393F", text_color="#fff",
                    font=("Segoe UI", 16, "bold"), command=self._remove_selected_image
                )
                remove_btn.pack(side="left", padx=(6,0))
                self.preview_frame.grid()
            except Exception as e:
                messagebox.showerror("Hata", f"Resim yüklenirken hata oluştu: {e}")

    def _remove_selected_image(self):
        self.selected_image_b64 = None
        self.selected_image_preview = None
        for widget in self.preview_frame.winfo_children():
            widget.destroy()
        self.preview_frame.grid_remove()

    def _create_volume_control(self):
        # Sağ alt köşeye ses ikonu ve slider ekle
        self.volume_frame = ctk.CTkFrame(self.window, fg_color="transparent")
        self.volume_frame.place(relx=0.22, rely=0.97, anchor="sw")
        # Daha küçük ve soft hoparlör ikonu
        self.volume_icon = ctk.CTkButton(
            self.volume_frame,
            width=28,
            height=28,
            text="",
            fg_color="transparent",
            hover_color="#3A4151",
            image=self._get_volume_icon(),
            command=self._toggle_volume_popup
        )
        self.volume_icon.pack(side="left", padx=2, pady=2)

    def _get_volume_icon(self):
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        # Hoparlör gövdesi (daha küçük ve yumuşak)
        draw.polygon([(4, 8), (10, 8), (16, 4), (16, 20), (10, 16), (4, 16)], fill="#B9BBBE")
        # Ses dalgaları (daha ince)
        draw.arc([15, 7, 23, 17], 300, 60, fill="#B9BBBE", width=2)
        return ImageTk.PhotoImage(img)

    def _toggle_volume_popup(self):
        if self.volume_popup and self.volume_popup.winfo_exists():
            self.volume_popup.destroy()
            self.volume_popup = None
            return
        self.volume_popup = tk.Toplevel(self.window)
        self.volume_popup.overrideredirect(True)
        # Modern, yumuşak, köşeleri yuvarlatılmış ve hafif gölgeli popup
        x = self.window.winfo_rootx() + int(self.window.winfo_width() * 0.22)
        y = self.window.winfo_rooty() + int(self.window.winfo_height() * 0.97) - 48
        self.volume_popup.geometry(f"90x36+{x}+{y}")
        self.volume_popup.configure(bg="#232428")
        # Gölge efekti için ekstra bir frame
        shadow = tk.Frame(self.volume_popup, bg="#18191C", bd=0, highlightthickness=0)
        shadow.place(relx=0.03, rely=0.13, relwidth=0.94, relheight=0.8)
        # Asıl popup içeriği
        popup_frame = ctk.CTkFrame(self.volume_popup, fg_color="#232428", corner_radius=12)
        popup_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        slider = ctk.CTkSlider(popup_frame, from_=0, to=1, number_of_steps=20, width=70, height=12, progress_color=COLORS['accent'], button_color=COLORS['accent'])
        slider.set(self.volume)
        slider.pack(padx=10, pady=10)
        slider.bind("<B1-Motion>", lambda e: self._set_volume(slider.get()))
        slider.bind("<ButtonRelease-1>", lambda e: self._set_volume(slider.get()))
        self.volume_popup.bind("<FocusOut>", lambda e: self.volume_popup.destroy())
        self.volume_popup.focus_set()

    def _set_volume(self, value):
        self.volume = float(value)
        try:
            pygame.mixer.music.set_volume(self.volume)
        except Exception:
            pass

    def play_notify_sound(self):
        def _play():
            try:
                import os
                # Ses dosyasının yolunu düzelt: network_chat/assets/notify.wav
                sound_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'assets', 'notify.wav')
                if not os.path.exists(sound_path):
                    print(f"Ses dosyası bulunamadı: {sound_path}")
                    return
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                sound = pygame.mixer.Sound(sound_path)
                sound.set_volume(self.volume)
                sound.play()
                print("Ses çalındı!")  # Debug için
            except Exception as e:
                print(f"Ses çalınamadı: {e}")
        import threading
        threading.Thread(target=_play).start()

    def _show_image_popup(self, img_data):
        import tkinter as tk
        from PIL import Image, ImageTk
        from io import BytesIO
        from tkinter import filedialog, messagebox
        popup = tk.Toplevel(self.window)
        popup.title("Resim Önizleme")
        popup.configure(bg="#232428")
        img = Image.open(BytesIO(img_data))
        # Maksimum boyut: 600x600
        max_size = 600
        w, h = img.size
        scale = min(max_size / w, max_size / h, 1)
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        tkimg = ImageTk.PhotoImage(img)
        label = tk.Label(popup, image=tkimg, bg="#232428")
        label.image = tkimg  # Referans tut
        label.pack(padx=10, pady=10)
        
        def save_image():
            file_path = filedialog.asksaveasfilename(
                defaultextension=".png",
                filetypes=[("PNG files", "*.png"), ("All files", "*.*")]
            )
            if file_path:
                try:
                    img.save(file_path)
                    messagebox.showinfo("Başarılı", "Resim başarıyla kaydedildi.")
                except Exception as e:
                    messagebox.showerror("Hata", f"Resim kaydedilemedi: {e}")
        save_btn = tk.Button(popup, text="İndir", command=save_image, bg="#7289DA", fg="#fff", font=("Segoe UI", 12, "bold"))
        save_btn.pack(pady=(0, 10))
        popup.focus_set()

    def _show_create_channel_dialog(self):
        """Show dialog to create a new channel."""
        dialog = ctk.CTkToplevel(self.window)
        dialog.title("Create Channel")
        dialog.geometry("400x300")
        dialog.transient(self.window)
        dialog.grab_set()
        dialog.configure(fg_color=COLORS['bg_dark'])
        
        # Center dialog
        dialog.update_idletasks()
        width = dialog.winfo_width()
        height = dialog.winfo_height()
        x = (dialog.winfo_screenwidth() // 2) - (width // 2)
        y = (dialog.winfo_screenheight() // 2) - (height // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        
        # Create a frame for better styling
        frame = ctk.CTkFrame(dialog, fg_color=COLORS['bg_medium'], corner_radius=15)
        frame.pack(padx=20, pady=20, fill="both", expand=True)
        
        # Title
        title = ctk.CTkLabel(frame,
                           text="Create New Channel",
                           font=("Segoe UI", 20, "bold"),
                           text_color=COLORS['text'])
        title.pack(pady=(20, 10))
        
        # Channel name input
        name_label = ctk.CTkLabel(frame,
                                text="Channel name:",
                                font=("Segoe UI", 12),
                                text_color=COLORS['text_secondary'])
        name_label.pack(pady=(10, 5))
        
        name_entry = ctk.CTkEntry(frame,
                                font=("Segoe UI", 12),
                                fg_color=COLORS['bg_light'],
                                text_color=COLORS['text'],
                                border_color=COLORS['accent'],
                                corner_radius=10,
                                height=40)
        name_entry.pack(pady=10, padx=40, fill="x")
        name_entry.focus()
        
        # Password input
        password_label = ctk.CTkLabel(frame,
                                    text="Password (optional):",
                                    font=("Segoe UI", 12),
                                    text_color=COLORS['text_secondary'])
        password_label.pack(pady=(10, 5))
        
        password_entry = ctk.CTkEntry(frame,
                                    font=("Segoe UI", 12),
                                    fg_color=COLORS['bg_light'],
                                    text_color=COLORS['text'],
                                    border_color=COLORS['accent'],
                                    corner_radius=10,
                                    height=40,
                                    show="*")
        password_entry.pack(pady=10, padx=40, fill="x")
        
        # Options
        options_frame = ctk.CTkFrame(frame, fg_color="transparent")
        options_frame.pack(pady=10, padx=40, fill="x")
        
        is_encrypted_var = tk.BooleanVar(value=True)
        is_encrypted_check = ctk.CTkCheckBox(options_frame,
                                           text="Encrypted channel",
                                           variable=is_encrypted_var,
                                           text_color=COLORS['text'])
        is_encrypted_check.pack(anchor="w")
        
        is_private_var = tk.BooleanVar(value=False)
        is_private_check = ctk.CTkCheckBox(options_frame,
                                         text="Private channel",
                                         variable=is_private_var,
                                         text_color=COLORS['text'])
        is_private_check.pack(anchor="w", pady=(5, 0))
        
        def on_create():
            name = name_entry.get().strip()
            password = password_entry.get().strip() if password_entry.get().strip() else None
            
            if name:
                if self.client.create_channel(name, is_encrypted_var.get(), is_private_var.get(), password):
                    dialog.destroy()
                else:
                    messagebox.showerror("Error", "Failed to create channel. Please try again.")
            else:
                messagebox.showerror("Error", "Channel name cannot be empty.")
        
        # Create button
        create_button = ctk.CTkButton(frame,
                                    text="Oluştur",
                                    command=on_create,
                                    font=("Segoe UI", 12, "bold"),
                                    fg_color=COLORS['accent'],
                                    hover_color=COLORS['accent_hover'],
                                    corner_radius=10,
                                    height=40)
        create_button.pack(pady=(20, 10), anchor="center")
        
        # Enter tuşu ile de oluşturulsun
        dialog.bind("<Return>", lambda e: on_create())
    
    def _show_join_channel_dialog(self):
        """Show dialog to join a channel."""
        dialog = ctk.CTkToplevel(self.window)
        dialog.title("Join Channel")
        dialog.geometry("400x200")
        dialog.transient(self.window)
        dialog.grab_set()
        dialog.configure(fg_color=COLORS['bg_dark'])
        
        # Center dialog
        dialog.update_idletasks()
        width = dialog.winfo_width()
        height = dialog.winfo_height()
        x = (dialog.winfo_screenwidth() // 2) - (width // 2)
        y = (dialog.winfo_screenheight() // 2) - (height // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        
        # Create a frame for better styling
        frame = ctk.CTkFrame(dialog, fg_color=COLORS['bg_medium'], corner_radius=15)
        frame.pack(padx=20, pady=20, fill="both", expand=True)
        
        # Title
        title = ctk.CTkLabel(frame,
                           text="Join Channel",
                           font=("Segoe UI", 20, "bold"),
                           text_color=COLORS['text'])
        title.pack(pady=(20, 10))
        
        # Channel ID input
        id_label = ctk.CTkLabel(frame,
                              text="Channel ID:",
                              font=("Segoe UI", 12),
                              text_color=COLORS['text_secondary'])
        id_label.pack(pady=(10, 5))
        
        id_entry = ctk.CTkEntry(frame,
                              font=("Segoe UI", 12),
                              fg_color=COLORS['bg_light'],
                              text_color=COLORS['text'],
                              border_color=COLORS['accent'],
                              corner_radius=10,
                              height=40)
        id_entry.pack(pady=10, padx=40, fill="x")
        id_entry.focus()
        
        # Password input
        password_label = ctk.CTkLabel(frame,
                                    text="Password (if required):",
                                    font=("Segoe UI", 12),
                                    text_color=COLORS['text_secondary'])
        password_label.pack(pady=(10, 5))
        
        password_entry = ctk.CTkEntry(frame,
                                    font=("Segoe UI", 12),
                                    fg_color=COLORS['bg_light'],
                                    text_color=COLORS['text'],
                                    border_color=COLORS['accent'],
                                    corner_radius=10,
                                    height=40,
                                    show="*")
        password_entry.pack(pady=10, padx=40, fill="x")
        
        def on_join():
            channel_id = id_entry.get().strip()
            password = password_entry.get().strip() if password_entry.get().strip() else None
            
            if channel_id:
                if self.client.join_channel(channel_id, password):
                    dialog.destroy()
                else:
                    messagebox.showerror("Error", "Failed to join channel. Please check the ID and password.")
            else:
                messagebox.showerror("Error", "Channel ID cannot be empty.")
        
        # Join button
        join_button = ctk.CTkButton(frame,
                                  text="Join Channel",
                                  command=on_join,
                                  font=("Segoe UI", 12, "bold"),
                                  fg_color=COLORS['accent'],
                                  hover_color=COLORS['accent_hover'],
                                  corner_radius=10,
                                  height=40)
        join_button.pack(pady=20, padx=40, fill="x")
        
        # Bind Enter key
        id_entry.bind("<Return>", lambda e: on_join())

    def _on_channel_update(self, channel_id: str, channel_info: dict):
        """Handle channel update."""
        try:
            self._update_channel_list()
        except Exception as e:
            print(f"Error updating channel list: {e}")

    def _on_channel_message(self, channel_id: str, message: Message):
        """Handle incoming channel message."""
        try:
            # Only show message if we're in the current channel or it's a general message
            if not self.client.current_channel or channel_id == self.client.current_channel:
                timestamp = datetime.now().strftime("%H:%M")
                is_self = message.sender == self.client.username
                self._add_message_bubble(message, is_self, timestamp)
                
                # Eğer mesajı gönderen kendimiz değilsek bildirim sesi çal
                if message.sender != self.client.username:
                    # Eğer kendi durumun "Rahatsız Etmeyin" ise bildirim sesi çalma
                    if hasattr(self, 'status_var') and self.status_var.get() == "Rahatsız Etmeyin":
                        return
                    print(f"play_notify_sound çağrılıyor! sender={message.sender}, self={self.client.username}")
                    self.play_notify_sound()
        except Exception as e:
            print(f"Error handling channel message: {e}")

    def _update_channel_list(self):
        """Update the channel list display."""
        try:
            if not hasattr(self, 'channel_scroll_frame'):
                return
            # Önce eski butonları temizle
            for widget in self.channel_scroll_frame.winfo_children():
                widget.destroy()
            # General kanal
            def select_general():
                self.client.switch_channel(None)
                self._update_channel_list()
                self._update_channel_header()
            is_general_current = not self.client.current_channel
            general_btn = ctk.CTkButton(self.channel_scroll_frame,
                                        text="# general" + (" (Current)" if is_general_current else ""),
                                        fg_color=COLORS['accent'] if is_general_current else COLORS['bg_light'],
                                        text_color=COLORS['text'],
                                        command=select_general)
            general_btn.pack(fill="x", pady=2)
            # Diğer kanallar
            user_channels = self.client.get_user_channels()
            print("user_channels:", user_channels)
            for channel_info in user_channels:
                print("Adding channel button for:", channel_info)
                channel_name = channel_info.get('name', 'Unknown')
                channel_id = channel_info.get('id', '')
                is_current = self.client.current_channel == channel_id
                display = f"# {channel_name}"
                if is_current:
                    display += " (Current)"
                if channel_info.get('is_encrypted', False):
                    display += " 🔒"
                def make_select_func(cid):
                    return lambda: self._select_channel(cid)
                btn = ctk.CTkButton(self.channel_scroll_frame,
                                    text=display,
                                    fg_color=COLORS['accent'] if is_current else COLORS['bg_light'],
                                    text_color=COLORS['text'],
                                    command=make_select_func(channel_id))
                btn.pack(fill="x", pady=2)
            # Leave butonunu güncelle
            if self.client.current_channel:
                self.leave_channel_button.pack(pady=(0, 5))
            else:
                self.leave_channel_button.pack_forget()
        except Exception as e:
            print(f"Error updating channel list: {e}")

    def _on_channel_list_click(self, event):
        # Tıklanan satırı bul
        index = self.channel_listbox.index(f"@{event.x},{event.y}")
        line = int(str(index).split('.')[0]) - 1
        if hasattr(self, '_channel_line_map') and line in self._channel_line_map:
            channel_id = self._channel_line_map[line]
            self.client.switch_channel(channel_id)
            self._update_channel_list()
            self._update_channel_header()

    def _leave_selected_channel(self):
        if self.client.current_channel:
            self.client.leave_channel(self.client.current_channel)
            self.client.switch_channel(None)
            self._update_channel_list()
            self._update_channel_header()

    def _on_channel_create(self, channel_id: str, channel_info: dict):
        self.client.switch_channel(channel_id)
        self._update_channel_list()
        self._update_channel_header()
    def _on_channel_join(self, channel_id: str, channel_info: dict):
        self.client.switch_channel(channel_id)
        self._update_channel_list()
        self._update_channel_header() 