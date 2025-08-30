export async function getUsers() {
  // Dummy veri, backend'e bağlanınca fetch ile güncelle
  return ["Emre"];
}

export async function getMessages() {
  // Dummy veri, backend'e bağlanınca fetch ile güncelle
  return [];
}

export async function sendMessage(user, text) {
  // Dummy veri, backend'e bağlanınca fetch ile güncelle
  return { user, text };
} 