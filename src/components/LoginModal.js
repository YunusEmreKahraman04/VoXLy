import React, { useState } from "react";

function LoginModal({ onLogin }) {
  const [name, setName] = useState("");

  const handleLogin = () => {
    if (name.trim()) onLogin(name.trim());
  };

  return (
    <div style={{
      position: "fixed",
      top: 0, left: 0, right: 0, bottom: 0,
      background: "rgba(0,0,0,0.7)",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      zIndex: 1000
    }}>
      <div style={{
        background: "#23272a",
        padding: 32,
        borderRadius: 12,
        minWidth: 320,
        boxShadow: "0 2px 16px rgba(0,0,0,0.3)"
      }}>
        <h2 style={{ color: "#fff", marginBottom: 16 }}>Kullanıcı Adı</h2>
        <input
          style={{
            width: "100%",
            padding: 12,
            borderRadius: 6,
            border: "none",
            fontSize: 16,
            marginBottom: 16
          }}
          placeholder="Adınızı girin..."
          value={name}
          onChange={e => setName(e.target.value)}
          onKeyDown={e => e.key === "Enter" && handleLogin()}
        />
        <button
          style={{
            width: "100%",
            background: "#5865f2",
            color: "#fff",
            border: "none",
            borderRadius: 6,
            padding: "12px 0",
            fontWeight: 700,
            fontSize: 16,
            cursor: "pointer"
          }}
          onClick={handleLogin}
        >
          Giriş Yap
        </button>
      </div>
    </div>
  );
}

export default LoginModal; 