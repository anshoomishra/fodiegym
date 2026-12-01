let razorpayScriptPromise;

export function loadRazorpayCheckout() {
  if (window.Razorpay) return Promise.resolve();
  if (!razorpayScriptPromise) {
    razorpayScriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.onload = () => {
        if (window.Razorpay) resolve();
        else reject(new Error("Razorpay Checkout did not initialize."));
      };
      script.onerror = () => reject(new Error("Could not load Razorpay Checkout."));
      document.body.appendChild(script);
    }).catch((loadError) => {
      razorpayScriptPromise = null;
      throw loadError;
    });
  }
  return razorpayScriptPromise;
}
