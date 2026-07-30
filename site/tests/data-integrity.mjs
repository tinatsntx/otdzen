import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const root = new URL("../", import.meta.url);
const worksheets = JSON.parse(await readFile(new URL("src/data/worksheets.json", root), "utf8"));
const fees = JSON.parse(await readFile(new URL("src/data/fees.json", root), "utf8"));

assert.equal(worksheets.length, 4, "exactly four fictional worksheets");
const expected = {
  a: {
    advertisedPrice: 38900,
    discounts: -400,
    addOns: 2194,
    dealerFees: 888,
    taxes: 2438,
    titleRegistration: 391,
    rebates: 0,
    outTheDoorPrice: 44411,
    dealerControlledSubtotal: 3082,
    cashDown: 2000,
    amountFinanced: 44811,
    aprPercent: 7.9,
    termMonths: 84,
    monthlyPayment: 696,
    totalOfPayments: 58464,
    totalPaidOverLoanLife: 60464,
    financeCharge: 13653,
  },
  b: {
    advertisedPrice: 41250,
    discounts: -3500,
    addOns: 3138,
    dealerFees: 799,
    taxes: 2566,
    titleRegistration: 391,
    rebates: -500,
    outTheDoorPrice: 44144,
    dealerControlledSubtotal: 3937,
    cashDown: 5000,
    amountFinanced: 39144,
    aprPercent: 6.4,
    termMonths: 72,
    monthlyPayment: 656,
    totalOfPayments: 47232,
    totalPaidOverLoanLife: 52232,
    financeCharge: 8088,
  },
  c: {
    advertisedPrice: 39480,
    discounts: -250,
    addOns: 0,
    dealerFees: 1708,
    taxes: 2451,
    titleRegistration: 391,
    rebates: -1000,
    outTheDoorPrice: 42780,
    dealerControlledSubtotal: 1708,
    cashDown: 3000,
    amountFinanced: 39780,
    aprPercent: 8.9,
    termMonths: 72,
    monthlyPayment: 715,
    totalOfPayments: 51480,
    totalPaidOverLoanLife: 54480,
    financeCharge: 11700,
  },
  d: {
    advertisedPrice: 39150,
    discounts: -900,
    addOns: 0,
    dealerFees: 199,
    taxes: 2384,
    titleRegistration: 391,
    rebates: -500,
    outTheDoorPrice: 40724,
    dealerControlledSubtotal: 199,
    cashDown: 4000,
    amountFinanced: 36724,
    aprPercent: 5.9,
    termMonths: 60,
    monthlyPayment: 709,
    totalOfPayments: 42540,
    totalPaidOverLoanLife: 46540,
    financeCharge: 5816,
  },
};

const sum = (items) => items.reduce((total, item) => total + item.amount, 0);
for (const worksheet of worksheets) {
  assert.equal(worksheet.fictional, true, `${worksheet.id}: fictional flag`);
  assert.ok(worksheet.questionsToAsk.length >= 4, `${worksheet.id}: at least four questions`);
  const expectedRow = expected[worksheet.id];
  assert.ok(expectedRow, `${worksheet.id}: expected fixture`);
  assert.deepEqual(
    {
      advertisedPrice: worksheet.advertisedPrice,
      discounts: sum(worksheet.discounts),
      addOns: sum(worksheet.addOns),
      dealerFees: sum(worksheet.dealerFees),
      taxes: worksheet.taxes,
      titleRegistration: worksheet.titleRegistration,
      rebates: sum(worksheet.rebates),
      outTheDoorPrice: worksheet.outTheDoorPrice,
      dealerControlledSubtotal: worksheet.dealerControlledSubtotal,
      cashDown: worksheet.financingAssumptions.cashDown,
      amountFinanced: worksheet.financingAssumptions.amountFinanced,
      aprPercent: worksheet.financingAssumptions.aprPercent,
      termMonths: worksheet.financingAssumptions.termMonths,
      monthlyPayment: worksheet.financingAssumptions.monthlyPayment,
      totalOfPayments: worksheet.totalOfPayments,
      totalPaidOverLoanLife: worksheet.totalPaidOverLoanLife,
      financeCharge: worksheet.financeCharge,
    },
    expectedRow,
    `${worksheet.id}: exact fixture values`,
  );
  assert.equal(
    worksheet.advertisedPrice +
      sum(worksheet.discounts) +
      sum(worksheet.addOns) +
      sum(worksheet.dealerFees) +
      worksheet.taxes +
      worksheet.titleRegistration +
      sum(worksheet.rebates),
    worksheet.outTheDoorPrice,
    `${worksheet.id}: OTD arithmetic`,
  );
  assert.equal(
    sum(worksheet.addOns) + sum(worksheet.dealerFees),
    worksheet.dealerControlledSubtotal,
    `${worksheet.id}: dealer-controlled subtotal`,
  );
  assert.equal(
    worksheet.totalOfPayments + worksheet.financingAssumptions.cashDown,
    worksheet.totalPaidOverLoanLife,
    `${worksheet.id}: total-paid arithmetic`,
  );
}

assert.equal(worksheets[0].tradeAssumptions.netEquity, -2400, "A negative equity");
assert.equal(worksheets[0].financingAssumptions.amountFinanced, 44411 + 2400 - 2000);
assert.equal(worksheets[3].totalPaidOverLoanLife, worksheets[0].totalPaidOverLoanLife - 13924);

const validLineTypes = new Set([
  "doc",
  "addon",
  "tax",
  "registration",
  "rebate",
  "finance_condition",
  "other",
]);
const validClassifications = new Set(["legitimate", "negotiable", "red_flag"]);
assert.equal(fees.length, 30, "exactly 30 fee records");
for (const fee of fees) {
  assert.ok(validLineTypes.has(fee.feeLineType), `${fee.name}: valid feeLineType`);
  assert.ok(validClassifications.has(fee.classification), `${fee.name}: valid classification`);
  const words = fee.explanation.trim().split(/\s+/).length;
  assert.ok(words >= 25 && words <= 45, `${fee.name}: explanation has ${words} words`);
  assert.ok(fee.askThis.endsWith("?"), `${fee.name}: askThis is a question`);
  assert.ok(Array.isArray(fee.aliases) && fee.aliases.length > 0, `${fee.name}: aliases`);
}

console.log("Data integrity: 4 worksheet fixtures and 30 fee records passed.");
