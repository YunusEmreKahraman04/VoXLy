import React, { useState, useEffect } from "react";
import Sidebar from "./components/Sidebar";
import ChatWindow from "./components/ChatWindow";
import LoginModal from "./components/LoginModal";
import { getUsers, getMessages, sendMessage } from "./api";

function App() {
  const [username, setUsername] = useState("");
  const [users, setUsers] = useState([]);
  const [messages, setMessages] = useState([]);

  useEffect(() => {
    if (username) {
      getUsers().then(setUsers);
      getMessages().then(setMessages);
    }
  }, [username]);

  const handleSend = (msg) => {
    sendMessage(username, msg).then((newMsg) => {
      setMessages((prev) => [...prev, newMsg]);
    });
  };

  if (!username) {
    return <LoginModal onLogin={setUsername} />;
  }

  return (
    <div style={{ display: "flex", height: "100vh" }}>
      <Sidebar users={users} username={username} />
      <ChatWindow
        username={username}
        messages={messages}
        onSend={handleSend}
      />
    </div>
  );
}

export default App; 