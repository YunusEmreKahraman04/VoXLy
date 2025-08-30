import React from "react";
import MessageInput from "./MessageInput";

function ChatWindow({ username, messages, onSend }) {
  return (
    <div style={{
      flex: 1,
      background: "#36393f",
      display: "flex",
      flexDirection: "column"
    }}>
      <div style={{
        padding: "24px 32px 0 32px",
        borderBottom: "1px solid #23272a"
      }}>
        <h2 style={{ color: "#fff", fontWeight: 700 }}># general</h2>
      </div>
      <div style={{
        flex: 1,
        padding: 32,
        overflowY: "auto",
        color: "#fff"
      }}>
        {messages.length === 0 ? (
          <div style={{ color: "#43b581" }}>
            *** Connected as {username} ***
          </div>
        ) : (
          messages.map((msg, i) => (
            <div key={i} style={{ marginBottom: 12 }}>
              <span style={{ fontWeight: 700, color: "#7289da" }}>{msg.user}:</span> {msg.text}
            </div>
          ))
        )}
      </div>
      <MessageInput onSend={onSend} />
    </div>
  );
}

export default ChatWindow; 