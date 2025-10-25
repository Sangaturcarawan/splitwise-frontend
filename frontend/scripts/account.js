document.addEventListener("DOMContentLoaded", () => {
  const user = localStorage.getItem("currentUser");
  document.getElementById("accountInfo").innerHTML = `
    <p>Logged in as: ${user}</p>`;

  document.getElementById("lgoBtn").addEventListener("click", () => {
    localStorage.removeItem("currentUser");
    window.location.href = "index.html";
  });

  /*
  // 🔗 FUTURE: Fetch API (example for user profile)
  fetch("/api/user/profile")
    .then(res => res.json())
    .then(profile => {
      // Render profile info
    })
    .catch(console.error);
  */
});
