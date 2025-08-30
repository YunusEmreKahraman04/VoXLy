import React from "react";
import UserCard from "./UserCard";

function Sidebar({ users, username }) {
  return (
    <div style={{
      width: 280,
      background: "linear-gradient(180deg, #23272a 0%, #2c2f33 100%)",
      color: "#7289da",
      display: "flex",
      flexDirection: "column",
      justifyContent: "space-between"
    }}>
      <div>
        <h2 style={{ padding: "20px 0 0 24px", fontWeight: 700 }}>Connected Users</h2>
        <div>
          {users.map((user) => (
            <UserCard key={user} name={user} isSelf={user === username} />
          ))}
        </div>
      </div>
      <div style={{ padding: 16 }}>
        <UserCard name={username} isSelf />
      </div>
    </div>
  );
}

export default Sidebar; 