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

const ANDREW_RANKING = [
  [1, 0, 3, 2, 4], // 1  Garlic parm, Buffalo, Lemon pepper, Honey BBQ, Teriyaki
  [2, 0, 3, 1, 4], // 2  Golf, Football, Baseball, Basketball, Hockey
  [0, 2, 1, 4, 3], // 3  Cheese, Pickles, Bacon, Fried egg, Onion rings
  [2, 1, 4, 0, 3], // 4  Doritos, Sour Patch Kids, Twizzlers, Beef jerky, Sunflower seeds
  [1, 2, 0, 4, 3], // 5  Marvel, Harry Potter, Star Wars, Lord of the Rings, Fast & Furious
  [0, 2, 1, 4, 3], // 6  Beer, Old fashioned, Margarita, White Claw, Vodka soda
  [1, 0, 3, 4, 2], // 7  DMV, Helping someone move, IKEA, Yard work, Grocery shopping
  [4, 2, 3, 0, 1], // 8  Time travel, Teleportation, Reading minds, Flying, Invisibility
  [0, 1, 2, 4, 3], // 9  Dog, Cat, Fish, Hamster, Lizard
  [1, 0, 2, 3, 4]  // 10 Juggling, Karaoke, Steak, Parallel parking, Napping
];

// How many answers each player picks per question.
const PICKS = 2;

// Points for picking Andrew's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
