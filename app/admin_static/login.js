const form = document.getElementById("loginForm");
const errorBox = document.getElementById("loginError");
const submitButton = document.getElementById("loginButton");

form.addEventListener("submit", async event => {
  event.preventDefault();
  errorBox.textContent = "";
  submitButton.disabled = true;
  try {
    const response = await fetch("/api/admin/login", {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        telegram_id: Number(form.elements.username.value),
        password: form.elements.password.value,
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.detail || "Kirish amalga oshmadi.");
    window.location.replace("/admin");
  } catch (error) {
    errorBox.textContent = error.message;
    submitButton.disabled = false;
  }
});
