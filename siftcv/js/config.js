/* SiftCV settings. This is the only file you need to edit to run the business.
   Leave a value empty ('') to hide what depends on it. */
window.SIFT_CONFIG = {
  brand: 'SiftCV',

  // Your public web address, used in share messages. Example: 'https://yourname.github.io/siftcv/'
  siteUrl: '',

  // Business details shown on the Policies page (payment gateways ask for these).
  businessName: '',          // your legal or trade name
  businessAddress: '',       // city and state at least
  supportEmail: '',          // example: 'help@yourdomain.in'
  whatsappNumber: '',        // with country code, digits only. Example: '9198xxxxxxxx'

  // How customers pay. Use ONE of these.
  // 1. Payment gateway links (best: automatic receipts). Example: a Razorpay or Cashfree payment page URL.
  paymentLinks: { pro: '', team: '' },
  // 2. UPI to your own UPI ID (manual: you check the payment, then send the key).
  upiId: '',                 // example: 'yourname@okaxis'
  upiName: 'SiftCV',

  // Prices in rupees per month.
  prices: { pro: 99, team: 1999 },
  refundDays: 7,

  // Free plan limits.
  freeChecksPerDay: 5,
  freeBatchLimit: 3,
  teamBatchLimit: 500,

  // Paste the public key printed by: python tools/license_tool.py keygen
  // While this is empty, license keys cannot be activated.
  licensePublicKey: '',
  // IDs of license keys you have cancelled (see licenses_issued.csv).
  revokedLicenseIds: []
};
