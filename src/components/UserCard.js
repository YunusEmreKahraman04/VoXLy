import React from "react";

function UserCard({ name, isSelf }) {
  return (
    <div style={{
      display: "flex",
      alignItems: "center",
      marginBottom: 12,
      background: isSelf ? "#23272a" : "transparent",
      borderRadius: 8,
      padding: 8
    }}>
      <div style={{
        width: 36,
        height: 36,
        borderRadius: "50%",
        background: "#5865f2",
        color: "#fff",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        fontWeight: 700,
        fontSize: 20,
        marginRight: 12
      }}>
        {name[0].toUpperCase()}
      </div>
      <div>
        <div style={{ color: "#fff", fontWeight: 600 }}>{name}</div>
        {isSelf && <div style={{ color: "#43b581", fontSize: 12 }}>Çevrimiçi</div>}
      </div>
    </div>
  );
}

export default UserCard; 