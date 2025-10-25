document.getElementById("loginForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const username = document.getElementById("username").value;
  localStorage.setItem("currentUser", username);
  window.location.href = "dashboard.html";
});
