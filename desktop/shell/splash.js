const q = new URLSearchParams(location.search);
for (const id of ["text", "detail"]) document.getElementById(id).textContent = q.get(id) || "";
