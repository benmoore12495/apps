// Andrew Family Feud — questions & config.
// ANDREW_RANKING: for each question, the answer indexes in Andrew's order (#1 first).

const QUESTIONS = [
  { q: "Best wing flavor?",
    choices: ["Buffalo", "Garlic parmesan", "Honey BBQ", "Lemon pepper", "Teriyaki"] },
  { q: "Best sport to watch?",
    choices: ["Football", "Basketball", "Golf", "Baseball", "Hockey"] },
  { q: "Best burger topping?",
    choices: ["Cheese", "Bacon", "Pickles", "Onion rings", "Fried egg"] },
  { q: "Best road trip snack?",
    choices: ["Beef jerky", "Sour Patch Kids", "Doritos", "Sunflower seeds", "Twizzlers"] },
  { q: "Best movie franchise?",
    choices: ["Star Wars", "Marvel", "Harry Potter", "Fast & Furious", "Lord of the Rings"] },
  { q: "Best drink to order at a bar?",
    choices: ["Beer", "Margarita", "Old fashioned", "Vodka soda", "White Claw"] },
  { q: "Worst way to spend a Saturday?",
    choices: ["Helping someone move", "Waiting at the DMV", "Grocery shopping", "Assembling IKEA furniture", "Yard work"] },
  { q: "Best superpower?",
    choices: ["Flying", "Invisibility", "Teleportation", "Reading minds", "Time travel"] },
  { q: "Best pet?",
    choices: ["Dog", "Cat", "Fish", "Lizard", "Hamster"] },
  { q: "Andrew's secret talent?",
    choices: ["Karaoke", "Juggling", "Grilling a perfect steak", "Parallel parking", "Napping anywhere"] }
];

const ANDREW_RANKING = [null, null, null, null, null, null, null, null, null, null];

// How many answers each player picks per question.
const PICKS = 2;

// Points for picking Andrew's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
