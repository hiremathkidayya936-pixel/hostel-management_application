// ===== Auto-calculate total fee =====
function calculateTotal() {
    const room = parseInt(document.getElementById("room_fee").value) || 0;
    const mess = parseInt(document.getElementById("mess_fee").value) || 0;
    const gym = parseInt(document.getElementById("gym_fee").value) || 0;
    const donation = parseInt(document.getElementById("donation").value) || 0;
    const total = room + mess + gym + donation;
    document.getElementById("total").value = total > 0 ? "₹" + total.toLocaleString("en-IN") : "";
}

// ===== Confirmations =====
function confirmPayment() { return confirm("Mark this payment as Paid?"); }
function confirmDelete() { return confirm("Permanently delete this record?"); }
function confirmLogout() { return confirm("Are you sure you want to logout?"); }

// ===== Toggle password visibility =====
function togglePassword() {
    const input = document.getElementById("password");
    if (!input) return;
    input.type = input.type === "password" ? "text" : "password";
}

// ===== Mobile menu toggle =====
function toggleMenu() {
    const nav = document.getElementById("navLinks");
    if (nav) nav.classList.toggle("show");
}

// ===== Auto-dismiss flash messages =====
document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".flash-message").forEach(function (el) {
        setTimeout(function () {
            el.style.transition = "opacity 0.4s ease, transform 0.4s ease";
            el.style.opacity = "0";
            el.style.transform = "translateY(-10px)";
            setTimeout(function () { el.remove(); }, 400);
        }, 5000);
    });
});