document.addEventListener("DOMContentLoaded", () => {
  const friends = ["Ali", "Sarah", "John"];
  const container = document.getElementById("friendsList");

  container.innerHTML = friends
    .map(
      (frnd) => `
        <p>${frnd}</p>`
    )
    .join("");

  /*
  // 🔗 FUTURE: Fetch API
  fetch("/api/friends")
    .then(res => res.json())
    .then(data => {
      // Render fetched friends
    })
    .catch(console.error);
  */
});
