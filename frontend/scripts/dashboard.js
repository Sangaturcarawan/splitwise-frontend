document.addEventListener("DOMContentLoaded", () => {
  const user = localStorage.getItem("currentUser");
  document.getElementById(
    "balanceSummary"
  ).innerHTML = `<p>Welcome, ${user}!</p>`;

  const list = mockExpenses
    .map(
      (exp) => `
    <div class="expense">
        <p>${exp.description} - $${exp.amount} (Paid by ${exp.paidBy})</p>
    </div>
    `
    )
    .join("");

  document.getElementById("recentExpenses").innerHTML = `
    <h3>Recent Expenses</h3>${list}`;


  /*
  // 🔗 FUTURE: Fetch API call (uncomment when backend ready)
  fetch("/api/expenses?user=" + user)
    .then(res => res.json())
    .then(data => {
      // Render fetched expenses
    })
    .catch(err => console.error("Error fetching expenses:", err));
  */
 
});
