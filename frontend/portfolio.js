/* State transition shared by the browser and the frontend regression tests. */
(function (root) {
  'use strict';
  function nextPortfolio(current, reply) {
    if (Object.prototype.hasOwnProperty.call(reply, 'current_portfolio')) return reply.current_portfolio;
    if (reply.issues && reply.issues.length) return current;
    return reply.portfolio == null ? current : reply.portfolio;
  }
  root.PortfolioState = {nextPortfolio};
  if (typeof module !== 'undefined') module.exports = root.PortfolioState;
})(typeof globalThis !== 'undefined' ? globalThis : this);
