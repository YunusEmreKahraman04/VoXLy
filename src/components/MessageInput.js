import React, { useState } from "react";

function MessageInput({ onSend }) {
  const [value, setValue] = useState("");

  const handleSend = () => {
    if (value.trim()) {
      onSend(value);
      setValue("");
    }
  };

  return (
    <div style={{
      display: "flex",
      padding: 16,
      borderTop: "1px solid #23272a",
      background: "#2c2f33"
    }}>
      <input
        style={{
          flex: 1,
          background: "#23272a",
          color: "#fff",
          border: "none",
          borderRadius: 6,
          padding: "12px 16px",
          fontSize: 16,
          marginRight: 12
        }}
        placeholder="Message #general"
        value={value}
        onChange={e => setValue(e.target.value)}
        onKeyDown={e => e.key === "Enter" && handleSend()}
      />
      <button
        style={{
          background: "#5865f2",
          color: "#fff",
          border: "none",
          borderRadius: 6,
          padding: "0 24px",
          fontWeight: 700,
          fontSize: 16,
          cursor: "pointer"
        }}
        onClick={handleSend}
      >
        Send
      </button>
    </div>
  );
}

export default MessageInput; 