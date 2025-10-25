document.addEventListener("DOMContentLoaded", () => {
  const container = document.getElementById("groupList");

  container.innerHTML = mockGroups
    .map(
      (grp) => `
        <div class="group">
            <h3>${grp.name}</h3>
            <p>Members: ${grp.members.join(", ")}</p>
        </div>
    `
    )
    .join("");

  /*
  // 🔗 FUTURE: Fetch API
  fetch("/api/groups")
    .then(res => res.json())
    .then(groups => {
      // Render groups dynamically
    })
    .catch(err => console.error(err));
  */
});
