document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector(".menu-toggle");
  const nav = document.querySelector(".nav-links");
  if (toggle && nav) toggle.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  });
  const form = document.querySelector("#registration-form");
  if (form) form.addEventListener("submit", event => {
    const mobile = form.querySelector('[name="mobile"]');
    const digits = mobile.value.replace(/\s/g, "");
    if (!/^\+?[0-9]{10,15}$/.test(digits)) {
      event.preventDefault(); mobile.setCustomValidity("Enter a valid 10–15 digit mobile number."); mobile.reportValidity();
    } else mobile.setCustomValidity("");
  });
});