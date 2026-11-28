// Ben Family Feud — questions & config.
// BEN_RANKING: for each question, the answer indexes in Ben's order (#1 first).
// Leave a question as null until Ben ranks it; the host page can also set
// rankings live (stored in Firebase, which overrides these defaults).

const QUESTIONS = [
  { q: "Best Thanksgiving side dish?",
    choices: ["Mashed potatoes", "Stuffing", "Mac & cheese", "Green bean casserole", "Cranberry sauce"] },
  { q: "Best golf tournament to watch?",
    choices: ["The Masters", "U.S. Open", "The Open Championship", "PGA Championship", "Ryder Cup"] },
  { q: "Best pizza topping?",
    choices: ["Pepperoni", "Sausage", "Mushrooms", "Buffalo chicken", "Pineapple"] },
  { q: "Best fast food spot?",
    choices: ["Chick-fil-A", "McDonald's", "Chipotle", "Taco Bell", "Wendy's"] },
  { q: "Best kind of vacation?",
    choices: ["Beach", "Mountains / skiing", "Big city", "Golf trip", "Cruise"] },
  { q: "Best breakfast food?",
    choices: ["Bacon & eggs", "Pancakes", "Breakfast burrito", "Bagel", "Waffles"] },
  { q: "Worst household chore?",
    choices: ["Dishes", "Laundry", "Mowing the lawn", "Cleaning the bathroom", "Taking out the trash"] },
  { q: "Best holiday?",
    choices: ["Christmas", "Thanksgiving", "Fourth of July", "Halloween", "New Year's Eve"] },
  { q: "Best ice cream flavor?",
    choices: ["Cookie dough", "Mint chocolate chip", "Cookies & cream", "Chocolate", "Vanilla"] },
  { q: "Something Ben can't live without?",
    choices: ["Ranch dressing", "Crocs", "A tall glass of chocolate milk", "Reality TV", "Sunglasses"] }
];

const BEN_RANKING = [
  [2, 3, 1, 4, 0], // 1  Mac & cheese, Green bean casserole, Stuffing, Cranberry sauce, Mashed potatoes
  [0, 2, 1, 3, 4], // 2  Masters, The Open, U.S. Open, PGA Championship, Ryder Cup
  [0, 1, 2, 3, 4], // 3  Pepperoni, Sausage, Mushrooms, Buffalo chicken, Pineapple
  [2, 3, 0, 4, 1], // 4  Chipotle, Taco Bell, Chick-fil-A, Wendy's, McDonald's
  [3, 0, 1, 2, 4], // 5  Golf trip, Beach, Mountains, Big city, Cruise
  [2, 0, 3, 1, 4], // 6  Breakfast burrito, Bacon & eggs, Bagel, Pancakes, Waffles
  [3, 0, 1, 2, 4], // 7  Bathroom, Dishes, Laundry, Mowing, Trash
  [3, 1, 2, 4, 0], // 8  Halloween, Thanksgiving, Fourth of July, New Year's Eve, Christmas
  [0, 2, 1, 4, 3], // 9  Cookie dough, Cookies & cream, Mint chip, Vanilla, Chocolate
  [3, 4, 0, 2, 1]  // 10 Reality TV, Sunglasses, Ranch, Chocolate milk, Crocs
];

// How many answers each player picks per question.
const PICKS = 2;

// Points for picking Ben's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
const HOST_PASSWORD = "ben";
const DB_ROOT = "ben_feud";

// A player's picks for question qi as an array of choice indexes
// (handles Firebase turning arrays into objects and [-1] = unanswered).
function picksOf(player, qi) {
  const all = Array.isArray(player.answers) ? player.answers : Object.values(player.answers || {});
  const v = all[qi];
  const arr = Array.isArray(v) ? v : (v && typeof v === 'object') ? Object.values(v) : (v == null ? [] : [v]);
  return arr.filter(x => typeof x === 'number' && x >= 0);
}
