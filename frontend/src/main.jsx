import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { Boxes, CheckCircle2, LogOut, Minus, Plus, ShoppingCart, Trash2, Truck, UserRound } from "lucide-react";
import "./styles.css";

const API = {
  account: import.meta.env.VITE_ACCOUNT_API_URL || "http://localhost:8001",
  catalog: import.meta.env.VITE_CATALOG_API_URL || "http://localhost:8002",
  cartOrder: import.meta.env.VITE_CART_ORDER_API_URL || "http://localhost:8003",
  payment: import.meta.env.VITE_PAYMENT_API_URL || "http://localhost:8004",
  delivery: import.meta.env.VITE_DELIVERY_API_URL || "http://localhost:8005",
};

function App() {
  const [token, setToken] = useState(localStorage.getItem("token") || "");
  const [user, setUser] = useState(JSON.parse(localStorage.getItem("user") || "null"));
  const [page, setPage] = useState(localStorage.getItem("page") || "products");
  const [authMode, setAuthMode] = useState("login");
  const [authForm, setAuthForm] = useState({ name: "", email: "", phone: "", identifier: "", password: "", newPassword: "" });
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [category, setCategory] = useState("");
  const [selectedProduct, setSelectedProduct] = useState(null);
  const [cart, setCart] = useState([]);
  const [orders, setOrders] = useState([]);
  const [deliveries, setDeliveries] = useState({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const authHeaders = useMemo(() => ({ Authorization: `Bearer ${token}` }), [token]);
  const cartTotal = cart.reduce((sum, item) => sum + item.price * item.quantity, 0);
  const totalStock = products.reduce((sum, product) => sum + product.stock_quantity, 0);
  const totalInventoryValue = products.reduce((sum, product) => sum + product.stock_quantity * product.price, 0);
  const lowStockCount = products.filter((product) => product.stock_quantity <= 10).length;

  useEffect(() => {
    loadCatalog();
  }, []);

  useEffect(() => {
    localStorage.setItem("page", page);
  }, [page]);

  useEffect(() => {
    if (token) {
      loadCart();
      loadOrders();
    }
  }, [token]);

  async function apiFetch(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "Request failed" }));
      throw new Error(error.detail || "Request failed");
    }
    return response.json();
  }

  async function loadCatalog(activeCategory = category) {
    const [categoryData, productData] = await Promise.all([
      apiFetch(`${API.catalog}/categories`),
      apiFetch(`${API.catalog}/products${activeCategory ? `?category=${encodeURIComponent(activeCategory)}` : ""}`),
    ]);
    setCategories(categoryData.categories);
    setProducts(productData);
    setSelectedProduct(productData[0] || null);
  }

  async function loadCart() {
    const data = await apiFetch(`${API.cartOrder}/cart`, { headers: authHeaders });
    setCart(data);
  }

  async function loadOrders() {
    const data = await apiFetch(`${API.cartOrder}/orders`, { headers: authHeaders });
    setOrders(data);
    await Promise.all(data.filter((order) => order.status === "paid").map((order) => loadDelivery(order.id)));
  }

  async function submitAuth(event) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      if (authMode === "forgot") {
        const data = await apiFetch(`${API.account}/auth/forgot-password`, {
          method: "POST",
          body: JSON.stringify({ identifier: authForm.identifier, new_password: authForm.newPassword }),
        });
        setAuthMode("login");
        setAuthForm({ ...authForm, password: "", newPassword: "" });
        setMessage(data.message);
        return;
      }

      const endpoint = authMode === "login" ? "/auth/login" : "/auth/register";
      const body =
        authMode === "login"
          ? { identifier: authForm.identifier, password: authForm.password }
          : { name: authForm.name, email: authForm.email, phone: authForm.phone, password: authForm.password };
      const data = await apiFetch(`${API.account}${endpoint}`, { method: "POST", body: JSON.stringify(body) });
      localStorage.setItem("token", data.access_token);
      localStorage.setItem("user", JSON.stringify(data.user));
      setToken(data.access_token);
      setUser(data.user);
      setPage("products");
      setMessage(`Welcome, ${data.user.name}`);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  function logout() {
    localStorage.removeItem("token");
    localStorage.removeItem("user");
    setToken("");
    setUser(null);
    setCart([]);
    setOrders([]);
    setDeliveries({});
    setPage("account");
  }

  async function changeCategory(nextCategory) {
    setCategory(nextCategory);
    await loadCatalog(nextCategory);
  }

  async function addToCart(product) {
    if (!token) {
      setPage("account");
      setMessage("Please login before adding items to cart.");
      return;
    }
    await apiFetch(`${API.cartOrder}/cart`, {
      method: "POST",
      headers: authHeaders,
      body: JSON.stringify({
        product_id: product.id,
        name: product.name,
        price: product.price,
        image_url: product.image_url,
        quantity: 1,
      }),
    });
    setMessage(`${product.name} added to cart`);
    await loadCart();
    setPage("cart");
  }

  async function updateProductStock(product, nextStock) {
    const stock = Number(nextStock);
    if (!Number.isInteger(stock) || stock < 0) {
      setMessage("Stock quantity must be a whole number of 0 or more.");
      return;
    }

    const updatedProduct = await apiFetch(`${API.catalog}/products/${product.id}/stock`, {
      method: "PATCH",
      body: JSON.stringify({ stock_quantity: stock }),
    });
    setProducts((current) => current.map((item) => (item.id === updatedProduct.id ? updatedProduct : item)));
    setSelectedProduct((current) => (current?.id === updatedProduct.id ? updatedProduct : current));
    setMessage(`${updatedProduct.name} stock updated to ${updatedProduct.stock_quantity}.`);
  }

  async function updateQuantity(item, quantity) {
    if (quantity < 1) return;
    await apiFetch(`${API.cartOrder}/cart/${item.id}`, {
      method: "PUT",
      headers: authHeaders,
      body: JSON.stringify({ quantity }),
    });
    await loadCart();
  }

  async function removeFromCart(item) {
    await apiFetch(`${API.cartOrder}/cart/${item.id}`, { method: "DELETE", headers: authHeaders });
    await loadCart();
  }

  async function createOrder() {
    setBusy(true);
    setMessage("");
    try {
      const order = await apiFetch(`${API.cartOrder}/orders`, { method: "POST", headers: authHeaders });
      setMessage(`Order #${order.id} created. Complete payment to start delivery.`);
      await loadCart();
      await loadOrders();
      setPage("orders");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function payOrder(order) {
    setBusy(true);
    setMessage("");
    try {
      await apiFetch(`${API.payment}/payments/pay`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({ order_id: order.id, amount: order.total_amount, simulate_success: true }),
      });
      setMessage(`Payment successful for order #${order.id}`);
      await loadOrders();
      await loadDelivery(order.id);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function loadDelivery(orderId) {
    try {
      const data = await apiFetch(`${API.delivery}/deliveries/order/${orderId}`, { headers: authHeaders });
      setDeliveries((current) => ({ ...current, [orderId]: data }));
    } catch {
      setDeliveries((current) => ({ ...current, [orderId]: null }));
    }
  }

  function requireLogin(nextPage) {
    if (!user) {
      setPage("account");
      setMessage("Please login to continue.");
      return;
    }
    setPage(nextPage);
  }

  return (
    <main>
      <header className="topbar">
        <div>
          <h1>MicroShop</h1>
          <p>Books, fashion, sports gear, and electronics in one microservice demo.</p>
        </div>
        <div className="userbar">
          {user ? <span>{user.name}</span> : <span>Guest</span>}
          {user ? (
            <button className="iconButton" onClick={logout} title="Logout">
              <LogOut size={18} />
            </button>
          ) : null}
        </div>
      </header>

      <nav className="pageNav">
        <button className={page === "products" ? "active" : ""} onClick={() => setPage("products")}>Products</button>
        <button className={page === "inventory" ? "active" : ""} onClick={() => setPage("inventory")}>Inventory</button>
        <button className={page === "cart" ? "active" : ""} onClick={() => requireLogin("cart")}>Cart {cart.length ? `(${cart.length})` : ""}</button>
        <button className={page === "orders" ? "active" : ""} onClick={() => requireLogin("orders")}>Orders</button>
        <button className={page === "account" ? "active" : ""} onClick={() => setPage("account")}>Account</button>
      </nav>

      {message ? <div className="notice">{message}</div> : null}

      {page === "products" ? (
        <section className="pageBand">
          <div className="sectionHead">
            <h2>Products</h2>
            <div className="categoryTabs">
              <button className={!category ? "active" : ""} onClick={() => changeCategory("")}>All</button>
              {categories.map((item) => (
                <button key={item} className={category === item ? "active" : ""} onClick={() => changeCategory(item)}>{item}</button>
              ))}
            </div>
          </div>
          <div className="productLayout">
            <div className="productGrid">
              {products.map((product) => (
                <article key={product.id} className={`productCard ${selectedProduct?.id === product.id ? "selected" : ""}`} onClick={() => setSelectedProduct(product)}>
                  <img src={product.image_url} alt={product.name} />
                  <div>
                    <span>{product.category}</span>
                    <h3>{product.name}</h3>
                    <strong>${product.price.toFixed(2)}</strong>
                  </div>
                </article>
              ))}
            </div>
            {selectedProduct ? (
              <aside className="detailPanel">
                <img src={selectedProduct.image_url} alt={selectedProduct.name} />
                <span>{selectedProduct.category}</span>
                <h2>{selectedProduct.name}</h2>
                <p>{selectedProduct.description}</p>
                <div className="priceRow">
                  <strong>${selectedProduct.price.toFixed(2)}</strong>
                  <small>{selectedProduct.stock_quantity} in stock</small>
                </div>
                <button className="primary" onClick={() => addToCart(selectedProduct)}>
                  <ShoppingCart size={18} /> Add to Cart
                </button>
              </aside>
            ) : null}
          </div>
        </section>
      ) : null}

      {page === "inventory" ? (
        <section className="pageBand">
          <div className="sectionHead">
            <h2>Inventory</h2>
            <Boxes size={22} />
          </div>
          <div className="inventorySummary">
            <div>
              <span>Total Products</span>
              <strong>{products.length}</strong>
            </div>
            <div>
              <span>Total Stock</span>
              <strong>{totalStock}</strong>
            </div>
            <div>
              <span>Inventory Value</span>
              <strong>${totalInventoryValue.toFixed(2)}</strong>
            </div>
            <div>
              <span>Low Stock</span>
              <strong>{lowStockCount}</strong>
            </div>
          </div>
          <div className="inventoryPanel">
            {products.map((product) => (
              <article className="inventoryRow" key={product.id}>
                <img src={product.image_url} alt={product.name} />
                <div>
                  <strong>{product.name}</strong>
                  <span>{product.category} · ${product.price.toFixed(2)}</span>
                </div>
                <span className={`stockBadge ${product.stock_quantity <= 10 ? "low" : ""}`}>
                  {product.stock_quantity <= 10 ? "Low stock" : "In stock"}
                </span>
                <input
                  min="0"
                  type="number"
                  value={product.stock_quantity}
                  onChange={(event) => updateProductStock(product, event.target.value)}
                  aria-label={`Stock quantity for ${product.name}`}
                />
              </article>
            ))}
          </div>
        </section>
      ) : null}

      {page === "cart" && user ? (
        <section className="pageBand narrowPage">
          <div className="cartPanel">
            <div className="sectionHead">
              <h2>Cart</h2>
              <strong>${cartTotal.toFixed(2)}</strong>
            </div>
            {cart.length ? (
              <>
                {cart.map((item) => (
                  <div className="lineItem" key={item.id}>
                    <img src={item.image_url} alt={item.name} />
                    <div>
                      <strong>{item.name}</strong>
                      <span>${item.price.toFixed(2)}</span>
                    </div>
                    <div className="quantityControls">
                      <button className="iconButton" onClick={() => updateQuantity(item, item.quantity - 1)} title="Decrease quantity"><Minus size={16} /></button>
                      <span>{item.quantity}</span>
                      <button className="iconButton" onClick={() => updateQuantity(item, item.quantity + 1)} title="Increase quantity"><Plus size={16} /></button>
                      <button className="iconButton danger" onClick={() => removeFromCart(item)} title="Remove item"><Trash2 size={16} /></button>
                    </div>
                  </div>
                ))}
                <button className="primary full" onClick={createOrder} disabled={busy}>Create Order</button>
              </>
            ) : (
              <p className="empty">Your cart is empty.</p>
            )}
          </div>
        </section>
      ) : null}

      {page === "orders" && user ? (
        <section className="pageBand narrowPage">
          <div className="ordersPanel">
            <div className="sectionHead">
              <h2>Orders</h2>
              <Truck size={20} />
            </div>
            {orders.length ? (
              orders.map((order) => (
                <article className="orderCard" key={order.id}>
                  <div className="orderTop">
                    <div>
                      <strong>Order #{order.id}</strong>
                      <span>${order.total_amount.toFixed(2)}</span>
                    </div>
                    <span className={`status ${order.status}`}>{order.status.replaceAll("_", " ")}</span>
                  </div>
                  <p>{order.items.map((item) => `${item.quantity}x ${item.name}`).join(", ")}</p>
                  {order.status === "payment_pending" ? (
                    <button className="primary" onClick={() => payOrder(order)} disabled={busy}>
                      <CheckCircle2 size={18} /> Pay Now
                    </button>
                  ) : null}
                  {order.status === "paid" ? (
                    <div className="deliveryBox">
                      <strong>Delivery</strong>
                      {deliveries[order.id] ? (
                        <span>{deliveries[order.id].status.replaceAll("_", " ")} · ETA {deliveries[order.id].estimated_delivery_date}</span>
                      ) : (
                        <button onClick={() => loadDelivery(order.id)}>Track delivery</button>
                      )}
                    </div>
                  ) : null}
                </article>
              ))
            ) : (
              <p className="empty">No orders yet.</p>
            )}
          </div>
        </section>
      ) : null}

      {page === "account" ? (
        <section className="pageBand accountPage">
          {user ? (
            <div className="accountCard">
              <UserRound size={34} />
              <h2>{user.name}</h2>
              <p>{user.email}</p>
              <p>{user.phone}</p>
              <button className="primary" onClick={logout}>
                <LogOut size={18} /> Logout
              </button>
            </div>
          ) : (
            <div className="authPanel">
              <div className="authTabs">
                <button className={authMode === "login" ? "active" : ""} onClick={() => setAuthMode("login")}>Login</button>
                <button className={authMode === "register" ? "active" : ""} onClick={() => setAuthMode("register")}>Register</button>
                <button className={authMode === "forgot" ? "active" : ""} onClick={() => setAuthMode("forgot")}>Forgot Password</button>
              </div>
              <form onSubmit={submitAuth}>
                {authMode === "register" ? (
                  <>
                    <input placeholder="Name" value={authForm.name} onChange={(event) => setAuthForm({ ...authForm, name: event.target.value })} required />
                    <input placeholder="Email" type="email" value={authForm.email} onChange={(event) => setAuthForm({ ...authForm, email: event.target.value })} required />
                    <input placeholder="Phone number" value={authForm.phone} onChange={(event) => setAuthForm({ ...authForm, phone: event.target.value })} required />
                  </>
                ) : authMode === "forgot" ? (
                  <>
                    <input placeholder="Email or phone number" value={authForm.identifier} onChange={(event) => setAuthForm({ ...authForm, identifier: event.target.value })} required />
                    <input placeholder="New password" type="password" value={authForm.newPassword} onChange={(event) => setAuthForm({ ...authForm, newPassword: event.target.value })} required />
                  </>
                ) : (
                  <input placeholder="Email or phone number" value={authForm.identifier} onChange={(event) => setAuthForm({ ...authForm, identifier: event.target.value })} required />
                )}
                {authMode !== "forgot" ? (
                  <input placeholder="Password" type="password" value={authForm.password} onChange={(event) => setAuthForm({ ...authForm, password: event.target.value })} required />
                ) : null}
                <button className="primary" disabled={busy}>
                  {busy ? "Please wait" : authMode === "login" ? "Login" : authMode === "register" ? "Create Account" : "Update Password"}
                </button>
              </form>
            </div>
          )}
        </section>
      ) : null}
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
