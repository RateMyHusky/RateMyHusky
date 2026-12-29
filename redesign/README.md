# RateMyHusky, draft C

Components measured from Airbnb (search bar, category bar, photo cards, listing page, side panel); home opening after Luma.

- `npm run dev` starts the local database and backend, then http://localhost:5200
- `src/ui.jsx` shared components, `src/data.js` data, `src/style.css` styles; one file per page
- Coming-semester labels come from `/local/list` in `../local-db/serve.py` (`term`, and `nx` on each professor and class).
- Also has: rating form (`Rate.jsx`), sign-in, feedback and footer (`Modals.jsx`), saves synced to the account (`account.js`), Professor Paws (`Paws.jsx`), Feeling Lucky (`Lucky.jsx`), FAQ/Terms/Privacy (`Legal.jsx`, `src/live`).
- Sign-in is a test account (`/api/auth/dev-login`), not Google. Ratings and saves go to the local database only, and `refresh.sh` wipes them. Feedback is written to `../local-db/feedback.log`, not emailed.
- Professor Paws needs Groq keys in `../local-db/groq.env` (`groq1=...`); without them it shows matching student comments.
- Dark theme follows the system until you use the switch in the header. Colours are the variables at the top of `style.css`.
