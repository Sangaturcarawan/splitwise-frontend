document.addEventListener("DOMContentLoaded", () => {
  const feed = ["Faris added Lunch ($15)", "Ali added Grab ride ($10)"];

  document.getElementById("activityFeed").innerHTML = feed
    .map(
      (fd) => `
        <p>${fd}</p>`
    )
    .join("");

  /*
  // 🔗 FUTURE: Fetch API
  fetch("/api/activity")
    .then(res => res.json())
    .then(feed => {
      // Render activities
    })
    .catch(console.error);
  */
});
