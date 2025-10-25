const mockUser = localStorage.getItem("currentUser");

const mockExpenses = [
  {
    id: 1,
    description: "Lunch",
    amount: 15,
    paidBy: "Faris",
    splitBetween: ["Faris", "Ali"],
  },
  {
    id: 2,
    description: "Grab ride",
    amount: 10,
    paidBy: "Ali",
    splitBetween: ["Faris", "Ali"],
  },
];

const mockGroups = [
  { id: 1, name: "Trip to JB", members: ["Faris", "Ali"] },
  { id: 2, name: "Roommates", members: ["Faris", "Sarah", "Ali"] },
];

document.addEventListener("DOMContentLoaded", () => {
  const navbar = document.createElement("nav");
  navbar.innerHTML = `
    <a href="dashboard.html">Dashboard</a>
    <a href="groups.html">Groups</a>
    <a href="friends.html">Friends</a>
    <a href="activity.html">Activity</a>
    <a href="account.html">Account</a>
    `;
  document.body.prepend(navbar);
});
