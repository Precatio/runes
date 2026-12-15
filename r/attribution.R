# Attribueringsmodell: random forest (tidymodels + ranger) som väger samman geografi, stil, språkdrag, formler,
# runbigram och innehåll. Utvärderas med upprepad korsvalidering; delmodeller visar vad varje slags belägg bidrar med.
# Korsvalideringen görs både slumpvis (stratifierad per ristare) och grupperad per socken och härad, så att stenar
# från samma plats aldrig finns både i tränings- och testdata.
.here <- dirname(normalizePath(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE)[1])))
source(file.path(.here, "common.R"))
suppressPackageStartupMessages({
  library(tidymodels)
  library(ranger)
})
tidymodels_prefer()

a <- cli_args(); P <- a$params; out <- a$out; cdir <- P$corpus_dir
seed <- if (is.null(P$seed)) 2026 else P$seed
set.seed(seed)
MIN_CARVER <- 8
FOLDS <- 5
REPEATS <- 3
TREES <- 500
NEAR_KM <- 25

d <- read_corpus(P$corpus)
geo <- read.csv(file.path(cdir, "geography_stones.csv"), encoding = "UTF-8", stringsAsFactors = FALSE)
txt <- read.csv(file.path(cdir, "text_features.csv"), encoding = "UTF-8", stringsAsFactors = FALSE, check.names = FALSE)
full <- d %>% left_join(geo %>% select(signum, x, y, water_km), by = "signum") %>% left_join(txt, by = "signum") %>%
  mutate(x_km = x / 1000, y_km = y / 1000)
# Korsformen enligt Lagers typologi ur RAÄ:s Runor 2020 (src/attribution_features.py, skrivs av korpusjobbet):
# attribueringsmodellen version 2–3 (analysplaner/2026-11-04-attribuering-v2.md, -v3.md) behöll den
v2_path <- file.path(cdir, "attribution_v2.csv")
KORS <- character(0)
if (file.exists(v2_path)) {
  v2 <- read.csv(v2_path, encoding = "UTF-8", stringsAsFactors = FALSE, check.names = FALSE, na.strings = "")
  KORS <- grep("^kors_", names(v2), value = TRUE)
  full <- full %>% left_join(v2[, c("signum", KORS)], by = "signum")
}
# Sannolikheterna omkalibreras (p^a, omnormerat): skogens sannolikheter är för försiktiga. a valdes på sockenhalva 1 i
# provningen mot de signerade stenarna (analysplaner/2026-11-04-attribuering-v3.md, K0) och sänkte ECE från 0,34 till 0,14
A_CAL <- 1.8
calibrate <- function(P) { Q <- P^A_CAL; Q / pmax(rowSums(Q), 1e-300) }

tc <- trait_cols(d); cc <- cat_cols(d)
# Rock family from Rundata's material text (the same keyword lists as src/geology.FAMILIES): carver and rock type go
# together, so "Bergart" alone is the level the model must beat to say anything about the hand (METHODS.md 1i, 13)
FAMILY_WORDS <- list(
  granitoid = c("granit", "granodiorit", "tonalit", "pegmatit", "aplit", "monzonit", "syenit", "kvartsdiorit", "charnockit", "gråsten", "gnejsgranit", "granitgnejs"),
  gnejs = c("gnejs", "migmatit", "gråsten", "gnejsgranit", "granitgnejs"),
  sandsten = c("sandsten", "arenit", "arkos", "konglomerat", "siltsten", "gävlesandsten"),
  kalksten = c("kalksten", "märgel", "dolomit", "marmor"),
  basisk = c("diabas", "gabbro", "basalt", "amfibolit", "dolerit", "diorit"),
  vulkanisk = c("ryolit", "dacit", "porfyr", "andesit", "vulkanit", "leptit"),
  kvartsit = "kvartsit",
  metasediment = c("vacka", "skiffer", "fyllit", "lersten", "metasediment", "glimmerskiffer"))
material_family <- function(txt) {
  t <- tolower(ifelse(is.na(txt), "", txt))
  fam <- rep(NA_character_, length(t))
  for (f in names(FAMILY_WORDS)) {
    hit <- is.na(fam) & grepl(paste(FAMILY_WORDS[[f]], collapse = "|"), t)
    fam[hit] <- f
  }
  fam
}
full$material_family <- material_family(full$material)
fcols <- grep("^formula_", names(txt), value = TRUE)
bcols <- grep("^bg_", names(txt), value = TRUE)
SETS <- list(
  "Geografi" = c("x_km", "y_km", "province"),
  "Stil" = c("style", "cross", "short_twig", KORS),
  "Språk och innehåll" = c(tc, fcols, bcols, cc),
  "Bergart" = c("material_family"),
  "Alla" = c("x_km", "y_km", "province", "style", "cross", "short_twig", KORS, tc, fcols, bcols, cc)
)
GROUP <- c(setNames(rep("Geografi", 3), SETS$Geografi), setNames(rep("Stil", length(SETS$Stil)), SETS$Stil),
           setNames(rep("Språk och innehåll", length(SETS[[3]])), SETS[[3]]))
nominal <- c("province", "style", "material_family", tc, fcols)

train <- full %>% filter(!is.na(carver)) %>% group_by(carver) %>% filter(n() >= MIN_CARVER) %>% ungroup()
train$carver <- factor(train$carver)
lv <- levels(train$carver)
for (col in nominal) train[[col]] <- as.character(train[[col]])

# Nominal levels are fixed by the training stones; unseen values in new stones become "okänd"
train_levels <- lapply(setNames(nominal, nominal), function(col) union(sort(unique(na.omit(train[[col]]))), "okänd"))
prep_frame <- function(df, cols) {
  df <- df[, c(intersect("carver", names(df)), cols), drop = FALSE]
  for (col in intersect(nominal, cols)) {
    v <- as.character(df[[col]])
    v[is.na(v) | !(v %in% train_levels[[col]])] <- "okänd"
    df[[col]] <- factor(v, levels = train_levels[[col]])
  }
  df
}

make_wf <- function(cols, importance = "none") {
  rec <- recipe(carver ~ ., data = prep_frame(train, cols)) %>%
    step_novel(all_nominal_predictors()) %>%
    step_impute_median(all_numeric_predictors()) %>%
    step_zv(all_predictors())
  mod <- rand_forest(trees = TREES, min_n = 2) %>%
    set_engine("ranger", importance = importance, seed = seed, num.threads = max(1, parallel::detectCores() - 1)) %>%
    set_mode("classification")
  workflow() %>% add_recipe(rec) %>% add_model(mod)
}

# Grouping for the grouped cross-validation: stones without a parish or district form their own group
GROUPINGS <- c("Socken" = "parish", "Härad" = "district")
group_key <- function(level) {
  g <- as.character(train[[level]])
  ifelse(is.na(g) | !nzchar(g), paste0("_", train$signum), g)
}

folds_for <- function(cols, group = NULL) {
  set.seed(seed)
  df <- prep_frame(train, cols)
  if (is.null(group)) return(vfold_cv(df, v = FOLDS, repeats = REPEATS, strata = carver))
  # The folds are drawn on a copy with the group column and applied to the clean data, so that the group never
  # becomes a predictor. Stratification by carver is not possible when a parish has several carvers.
  g <- group_vfold_cv(df %>% mutate(.group = group_key(group)), group = .group, v = FOLDS, repeats = REPEATS)
  splits <- lapply(g$splits, function(s) make_splits(list(analysis = s$in_id, assessment = complement(s)), data = df))
  manual_rset(splits, ids = paste(g$id, if ("id2" %in% names(g)) g$id2 else "", sep = "_"))
}

pcols <- paste0(".pred_", lv)

# Out-of-fold probabilities when whole groups are held out. A carver whose stones all lie in the held-out group is
# missing from the training data; the model cannot propose that carver, so its probability is 0 (counted as wrong).
grouped_predictions <- function(cols, group) {
  folds <- folds_for(cols, group)
  wf <- make_wf(cols)
  rows <- lapply(folds$splits, function(s) {
    test <- assessment(s)
    P <- matrix(0, nrow(test), length(lv), dimnames = list(NULL, pcols))
    fit_i <- tryCatch(fit(wf, analysis(s)), error = function(e) NULL)
    if (!is.null(fit_i)) {
      pr <- predict(fit_i, test, type = "prob")
      for (cn in intersect(names(pr), pcols)) P[, cn] <- pr[[cn]]
    }
    data.frame(.row = complement(s), P, check.names = FALSE)
  })
  bind_rows(rows) %>% group_by(.row) %>% summarise(across(all_of(pcols), mean)) %>% arrange(.row) %>%
    mutate(carver = train$carver[.row])
}

evaluate <- function(name, group = NULL) {
  cols <- SETS[[name]]
  if (is.null(group)) {
    res <- fit_resamples(make_wf(cols), folds_for(cols), metrics = metric_set(accuracy, mn_log_loss),
                         control = control_resamples(save_pred = TRUE))
    pr <- collect_predictions(res, summarize = TRUE) %>% arrange(.row)
  } else {
    pr <- grouped_predictions(cols, group)
  }
  probs <- as.matrix(pr[, pcols])
  truth <- as.integer(pr$carver)
  rank_truth <- sapply(seq_len(nrow(probs)), function(i) sum(probs[i, ] > probs[i, truth[i]]) + 1)
  onehot <- outer(truth, seq_along(lv), "==") * 1
  list(name = name, preds = pr, probs = probs, truth = truth,
       accuracy = mean(rank_truth == 1), top3 = mean(rank_truth <= 3),
       log_loss = mean(-log(pmax(probs[cbind(seq_len(nrow(probs)), truth)], 1e-15))),
       brier = mean(rowSums((probs - onehot)^2)))
}
evals <- lapply(names(SETS), evaluate)
names(evals) <- names(SETS)
E <- evals[["Alla"]]

majority <- max(table(train$carver)) / nrow(train)
# Accuracy of the full model per rock family (out-of-fold), and the share of training stones per family
fam_of <- train$material_family[E$preds$.row]
per_family <- bind_rows(lapply(sort(unique(na.omit(fam_of))), function(f) {
  i <- which(fam_of == f)
  data.frame(family = f, n = length(i), accuracy = r3(mean((apply(E$probs[i, , drop = FALSE], 1, which.max)) == E$truth[i])),
             carvers = length(unique(E$truth[i])))
}))
ablation <- lapply(evals, function(e) list(features = e$name, accuracy = r3(e$accuracy), top3 = r3(e$top3),
                                           log_loss = r3(e$log_loss), brier = r3(e$brier)))

# The same evaluation with whole parishes and districts held out: does the model generalise to a new place?
Eg <- NULL
grouped <- lapply(GROUPINGS, function(level) {
  ev <- lapply(names(SETS), function(n) evaluate(n, level))
  if (identical(level, "parish")) Eg <<- ev[[match("Alla", names(SETS))]]
  list(level = level, n_groups = length(unique(group_key(level))),
       ablation = lapply(ev, function(e) list(features = e$name, accuracy = r3(e$accuracy), top3 = r3(e$top3),
                                              log_loss = r3(e$log_loss), brier = r3(e$brier))))
})

# The full model with whole parishes held out (reused from grouped above, avoiding 15 redundant RF fits):
# the probabilities that "någon annan" and the calibration are judged on (analysplaner/2026-11-04-attribuering-provad.md)
if (is.null(Eg)) Eg <- evaluate("Alla", "parish")
ece_of <- function(P, truth) {
  pm <- apply(P, 1, max); ok <- apply(P, 1, which.max) == truth
  b <- cut(pm, seq(0, 1, 0.1), include.lowest = TRUE)
  t <- data.frame(b, pm, ok) %>% group_by(b) %>% summarise(n = n(), p = mean(pm), a = mean(ok), .groups = "drop")
  sum(t$n * abs(t$p - t$a)) / sum(t$n)
}
calibration_grouped <- list(a = A_CAL, ece_before = r3(ece_of(Eg$probs, Eg$truth)), ece_after = r3(ece_of(calibrate(Eg$probs), Eg$truth)),
                            accuracy = r3(Eg$accuracy))

# Calibration of the full model (out-of-fold)
pmax_ <- apply(E$probs, 1, max)
pred_ <- apply(E$probs, 1, which.max)
correct <- pred_ == E$truth
bins <- cut(pmax_, breaks = seq(0, 1, 0.1), include.lowest = TRUE)
calib <- data.frame(bin = bins, p = pmax_, correct = correct) %>% group_by(bin) %>%
  summarise(n = n(), mean_p = mean(p), accuracy = mean(correct)) %>% filter(n > 0)
ece <- sum(calib$n * abs(calib$mean_p - calib$accuracy)) / sum(calib$n)
reliab <- lapply(c(0.3, 0.5, 0.7), function(t) {
  s <- pmax_ >= t
  list(threshold = t, n = sum(s), share_of_stones = r3(mean(s)), accuracy = if (any(s)) r3(mean(correct[s])) else NA)
})

per_carver <- lapply(seq_along(lv), function(j) {
  s <- E$truth == j
  list(carver = lv[j], n = sum(s), recall = r3(mean(pred_[s] == j)),
       precision = if (any(pred_ == j)) r3(mean(E$truth[pred_ == j] == j)) else NA)
})
# Same levels on both sides, also when a carver is never the first choice
conf <- table(truth = factor(lv[E$truth], levels = lv), pred = factor(lv[pred_], levels = lv))
confused <- as.data.frame(conf, stringsAsFactors = FALSE) %>% filter(truth != pred, Freq > 0) %>%
  arrange(desc(Freq)) %>% head(12)

# Final model on all training stones, with permutation importance
set.seed(seed)
final <- fit(make_wf(SETS$Alla, importance = "permutation"), prep_frame(train, SETS$Alla))
imp <- extract_fit_engine(final)$variable.importance
imp_df <- data.frame(feature = names(imp), importance = as.numeric(imp)) %>% arrange(desc(importance))
bg_names <- if (file.exists(file.path(cdir, "text.json"))) fromJSON(file.path(cdir, "text.json"))$bigrams else character(0)
label_feature <- function(f) {
  if (f %in% names(TRAIT_LABELS)) return(TRAIT_LABELS[[f]])
  if (f %in% names(CAT_LABELS)) return(CAT_LABELS[[f]])
  if (startsWith(f, "bg_")) { i <- as.integer(sub("bg_", "", f)); return(paste0("Runbigram ", bg_names[i])) }
  if (startsWith(f, "kors_")) return(if (f == "kors_beskriven") "Korsform beskriven" else paste0("Korsform ", sub("kors_", "", f)))
  c(x_km = "Öst–väst (km)", y_km = "Nord–syd (km)", province = "Landskap", style = "Stilgrupp", cross = "Kors",
    short_twig = "Kortkvistrunor", formula_raising = "Resarformel", formula_monument = "Monument",
    formula_order = "Ordföljd", formula_signature = "Ristarsignatur", formula_prayer = "Bön")[[f]] %||% f
}
`%||%` <- function(x, y) if (is.null(x) || is.na(x)) y else x
imp_df$label <- vapply(imp_df$feature, function(f) tryCatch(label_feature(f), error = function(e) f), character(1))
imp_df$group <- unname(GROUP[imp_df$feature])
group_imp <- imp_df %>% group_by(group) %>% summarise(importance = sum(pmax(importance, 0))) %>%
  mutate(share = importance / sum(importance))

# Predictions for runestones without a certain carver near the training stones (closed set: only these carvers)
train_xy <- as.matrix(train[!is.na(train$x), c("x", "y")])
cand <- full %>% filter(is.na(carver), !is.na(x))
nearest <- sapply(seq_len(nrow(cand)), function(i) min(sqrt((train_xy[, 1] - cand$x[i])^2 + (train_xy[, 2] - cand$y[i])^2)) / 1000)
cand$near_km <- nearest
cand <- cand %>% filter(near_km <= NEAR_KM)
for (col in nominal) cand[[col]] <- as.character(cand[[col]])
cp <- predict(final, prep_frame(cand, SETS$Alla), type = "prob")
cpm <- as.matrix(cp[, pcols])
# p, p2, p3 stay the forest's own probabilities: the stone overview's thresholds (src/stone_overview.py), the
# reliability texts (src/r_findings.py) and "någon annan" were chosen and blind-tested on them. The calibrated ones
# (p^A_CAL renormalised) are added as p_cal, p2_cal, p3_cal for display.
cpm_cal <- calibrate(cpm)
top_k <- function(row, k = 3) { o <- order(-row)[1:k]; list(carvers = lv[o], p = r3(row[o]), o = o) }
predictions <- lapply(seq_len(nrow(cand)), function(i) {
  t <- top_k(cpm[i, ])
  rundata <- if (!is.na(cand$carvers_all[i])) cand$carvers_all[i] else ""
  list(signum = cand$signum[i], province = cand$province[i], place = cand$place[i], near_km = r1(cand$near_km[i]),
       top = t$carvers[1], p = t$p[1], second = t$carvers[2], p2 = t$p[2], third = t$carvers[3], p3 = t$p[3],
       p_cal = r3(cpm_cal[i, t$o[1]]), p2_cal = r3(cpm_cal[i, t$o[2]]), p3_cal = r3(cpm_cal[i, t$o[3]]),
       rundata_uncertain = rundata,
       agrees_rundata = if (nzchar(rundata)) t$carvers[1] %in% strsplit(rundata, ";")[[1]] else NA)
})
predictions <- predictions[order(-sapply(predictions, `[[`, "p"))]
unc <- Filter(function(p) nzchar(p$rundata_uncertain), predictions)

# ---- "someone else" (open set) ---------------------------------------------------------------------------------
# The model only knows the carvers in lv, so a stone by anyone else still gets one of their names. It says "någon
# annan" when its first choice has a probability below a threshold. Unknown carvers are imitated by leaving each
# carver out in turn: a model trained on all stones of the others predicts the left-out carver's stones. The threshold
# maximises (share of those stones flagged) + (share of known stones not flagged) − 1, the known stones' probabilities
# being the cross-validated ones above. It is then tried on stones it was not chosen on: those by carvers with a
# certain attribution but fewer than MIN_CARVER stones, within NEAR_KM of a training stone, predicted by the final model.
fit_on <- function(df, cols) {
  df <- prep_frame(df, cols)
  df$carver <- droplevels(df$carver)
  rec <- recipe(carver ~ ., data = df) %>% step_novel(all_nominal_predictors()) %>%
    step_impute_median(all_numeric_predictors()) %>% step_zv(all_predictors())
  mod <- rand_forest(trees = TREES, min_n = 2) %>%
    set_engine("ranger", seed = seed, num.threads = max(1, parallel::detectCores() - 1)) %>% set_mode("classification")
  fit(workflow() %>% add_recipe(rec) %>% add_model(mod), df)
}
top_p <- function(m, df) apply(as.matrix(predict(m, prep_frame(df, SETS$Alla)[, SETS$Alla, drop = FALSE], type = "prob")), 1, max)
set.seed(seed)
loco <- bind_rows(lapply(lv, function(cn) {
  m <- fit_on(train[train$carver != cn, ], SETS$Alla)
  data.frame(carver = cn, p = top_p(m, train[train$carver == cn, ]))
}))
known_p <- apply(Eg$probs, 1, max)
correct_g <- apply(Eg$probs, 1, which.max) == Eg$truth
grid <- seq(0.05, 0.6, by = 0.005)
J <- sapply(grid, function(t) mean(loco$p < t) + mean(known_p >= t) - 1)
threshold <- grid[which.max(J)]
for (i in seq_along(predictions)) predictions[[i]]$someone_else <- predictions[[i]]$p < threshold

small <- full %>% filter(!is.na(carver), !(carver %in% lv), !is.na(x))
small$near_km <- sapply(seq_len(nrow(small)), function(i) min(sqrt((train_xy[, 1] - small$x[i])^2 + (train_xy[, 2] - small$y[i])^2)) / 1000)
small <- small %>% filter(near_km <= NEAR_KM)
for (col in nominal) small[[col]] <- as.character(small[[col]])
sp <- as.matrix(predict(final, prep_frame(small, SETS$Alla)[, SETS$Alla, drop = FALSE], type = "prob")[, pcols])
small_top <- apply(sp, 1, max)
small_pred <- lv[apply(sp, 1, which.max)]
open_set <- list(
  threshold = threshold, J = r3(max(J)),
  known = list(n = length(known_p), flagged = r3(mean(known_p < threshold)),
               accuracy_kept = r3(mean(correct_g[known_p >= threshold])), accuracy_all = r3(mean(correct_g))),
  left_out = list(n = nrow(loco), flagged = r3(mean(loco$p < threshold)),
                  per_carver = lapply(lv, function(cn) list(carver = cn, n = sum(loco$carver == cn),
                                                              flagged = r3(mean(loco$p[loco$carver == cn] < threshold))))),
  small_carvers = list(n = nrow(small), carvers = length(unique(small$carver)), flagged = r3(mean(small_top < threshold)),
                       median_p = r3(median(small_top)), median_p_known = r3(median(known_p)),
                       stones = lapply(order(small_top), function(i) list(signum = small$signum[i], carver = small$carver[i],
                                                                         top = small_pred[i], p = r3(small_top[i]),
                                                                         someone_else = small_top[i] < threshold))),
  method = paste(
    "Modellen säger 'någon annan' när förstavalets sannolikhet är under", threshold, ". Gränsen valdes så att den bäst",
    "skiljer stenar av en ristare som modellen inte tränats på (varje ristare utelämnad i tur och ordning) från de kända",
    "ristarnas korsvaliderade stenar, och prövades sedan på stenar av ristare med färre än", MIN_CARVER, "stenar inom",
    NEAR_KM, "km, som inte användes när gränsen valdes."))

# ---- figures ------------------------------------------------------------------------------------------------
# Figure labels in the figure's language (the JSON keeps the Swedish keys)
SETN <- c("Geografi" = tr("Geografi", "Geography"), "Stil" = tr("Stil", "Style"),
          "Språk och innehåll" = tr("Språk och innehåll", "Language and content"), "Bergart" = tr("Bergart", "Rock type"),
          "Alla" = tr("Alla", "All"))
MET <- c(tr("Rätt ristare först", "Correct first choice"), tr("Rätt ristare bland tre främsta", "Correct among first three"),
         tr("Rätt först, ny socken", "Correct first choice, new parish"))
gp <- setNames(sapply(grouped[["Socken"]]$ablation, `[[`, "accuracy"), names(SETS))
ab <- bind_rows(lapply(evals, function(e) data.frame(set = e$name, metric = MET, value = c(e$accuracy, e$top3, gp[[e$name]]))))
ab$set <- factor(unname(SETN[ab$set]), levels = unname(SETN[names(SETS)]))
ab$metric <- factor(ab$metric, levels = MET)
p <- ggplot(ab, aes(set, value, fill = metric)) +
  geom_col(position = position_dodge(width = 0.75), width = 0.7, colour = "white", linewidth = 0.5) +
  geom_text(aes(label = sprintf("%.0f %%", 100 * value)), position = position_dodge(width = 0.75), vjust = -0.4,
            size = 2.8, colour = INK) +
  geom_hline(yintercept = majority, linetype = "dashed", colour = MUTED, linewidth = 0.4) +
  scale_fill_manual(values = SERIES[1:3], name = NULL) +
  scale_y_continuous(labels = scales::percent, limits = c(0, 1.05), expand = c(0, 0)) +
  labs(title = tr("Vad varje slags belägg räcker till", "What each kind of evidence achieves"), x = NULL,
       y = tr("Andel stenar (korsvaliderat)", "Share of stones (cross-validated)"),
       subtitle = sprintf(tr("%d säkra stenar av %d ristare; %d-faldig korsvalidering upprepad %d gånger.\nStreckat: gissa alltid den vanligaste ristaren (%.0f %%).",
                             "%d stones with a certain carver, %d carvers; %d-fold cross-validation repeated %d times.\nDashed: always guess the most common carver (%.0f %%)."),
                          nrow(train), length(lv), FOLDS, REPEATS, 100 * majority)) +
  theme_runor() + theme(panel.grid.major.x = element_blank())
fig_ablation <- save_fig(p, out, "modell_delmodeller.png", 7.5, 4.5)

p <- ggplot(calib, aes(mean_p, accuracy)) +
  geom_abline(slope = 1, intercept = 0, colour = MUTED, linetype = "dashed", linewidth = 0.4) +
  geom_line(colour = SERIES[1], linewidth = 0.7) +
  geom_point(aes(size = n), colour = SERIES[1]) +
  scale_size_area(max_size = 6, name = tr("Antal stenar", "Stones")) +
  coord_equal(xlim = c(0, 1), ylim = c(0, 1)) +
  labs(title = "Hur väl sannolikheterna stämmer", x = tr("Modellens sannolikhet för sitt förstaval", "The model's probability for its first choice"),
       y = tr("Andel där förstavalet var rätt", "Share of correct first choices"), subtitle = sprintf("Förväntat kalibreringsfel (ECE): %.3f", ece)) +
  theme_runor()
fig_calib <- save_fig(p, out, "modell_kalibrering.png", 5.5, 5.5)

ti <- head(imp_df, 20)
label_en <- function(f) {
  if (f %in% names(TRAIT_LABELS_EN)) return(TRAIT_LABELS_EN[[f]])
  if (f %in% names(CAT_LABELS_EN)) return(CAT_LABELS_EN[[f]])
  if (f %in% names(FORMULA_LABELS_EN)) return(FORMULA_LABELS_EN[[f]])
  if (startsWith(f, "bg_")) return(paste0("Rune bigram ", bg_names[as.integer(sub("bg_", "", f))]))
  if (startsWith(f, "kors_")) return(if (f == "kors_beskriven") "Cross form described" else paste0("Cross form ", sub("kors_", "", f)))
  c(x_km = "East–west position (km)", y_km = "North–south position (km)", province = "Province", style = "Style group",
    cross = "Cross", short_twig = "Short-twig runes")[[f]] %||% f
}
if (identical(LANG, "en")) ti$label <- vapply(ti$feature, function(f) tryCatch(label_en(f), error = function(e) f), character(1))
ti$label <- factor(ti$label, levels = rev(unique(ti$label)))
ti$group <- unname(SETN[ti$group])
p <- ggplot(ti, aes(importance, label, fill = group)) +
  geom_col(width = 0.7) +
  scale_fill_manual(values = setNames(SERIES, unname(SETN[c("Geografi", "Stil", "Språk och innehåll")])), name = NULL) +
  labs(title = "Variabler som modellen lutar sig mest mot", x = tr("Permutationsvikt", "Permutation importance"), y = NULL) +
  theme_runor() + theme(panel.grid.major.y = element_blank())
fig_imp <- save_fig(p, out, "modell_variabler.png", 7.5, 5.5)

cm <- as.data.frame(prop.table(conf, 1))
cm$truth <- factor(cm$truth, levels = rev(lv)); cm$pred <- factor(cm$pred, levels = lv)
p <- ggplot(cm, aes(pred, truth, fill = Freq)) +
  geom_tile(colour = "white", linewidth = 0.4) +
  scale_fill_gradient(low = "white", high = SEQ[3], name = tr("Andel", "Share"), labels = scales::percent) +
  labs(title = "Förväxlingar", x = tr("Modellens förstaval", "The model's first choice"),
       y = tr("Ristare enligt Rundata", "Carver in the database")) +
  theme_runor() + theme(axis.text.x = element_text(angle = 45, hjust = 1), panel.grid.major = element_blank())
fig_conf <- save_fig(p, out, "modell_forvaxling.png", 8, 7)

oof <- data.frame(signum = train$signum[E$preds$.row], carver = lv[E$truth], E$probs, check.names = FALSE)
write.csv(oof, file.path(out, "attribution_oof.csv"), row.names = FALSE, fileEncoding = "UTF-8")
saveRDS(list(final = final, levels = lv, cols = SETS$Alla, nominal = nominal, train_levels = train_levels, train_xy = train_xy,
             near_km = NEAR_KM, threshold = threshold, cal_a = A_CAL), file.path(out, "attribution_model.rds"))

result <- list(
  n_train = nrow(train), carvers = lv, min_inscriptions = MIN_CARVER, folds = FOLDS, repeats = REPEATS, trees = TREES,
  majority_baseline = r3(majority), ablation = unname(ablation), grouped_cv = grouped,
  material = list(per_family = per_family, n_without_family = sum(is.na(train$material_family))),
  calibration = list(ece = r3(ece), bins = calib %>% mutate(across(c(mean_p, accuracy), r3)), reliability = reliab,
                     grouped = calibration_grouped),
  per_carver = per_carver, confused = confused,
  importance = head(imp_df %>% mutate(importance = signif(importance, 3)), 30),
  group_importance = group_imp %>% mutate(across(c(importance, share), r3)),
  # All suggestions, not only the strongest: Stenöversikten (src/stone_overview.py) needs the model's answer for every stone
  predictions = predictions, n_predictions = length(predictions), near_km = NEAR_KM,
  uncertain = list(n = length(unc), agree = sum(sapply(unc, function(p) isTRUE(p$agrees_rundata)))),
  open_set = open_set, n_someone_else = sum(sapply(predictions, `[[`, "someone_else")),
  figures = list(ablation = fig_ablation, calibration = fig_calib, importance = fig_imp, confusion = fig_conf),
  method = paste(
    "Random forest (Breiman 2001; ranger, tidymodels) med", TREES, "träd tränades på svenska vikingatida runstenar med en",
    "säker ristare i Rundata, för ristare med minst", MIN_CARVER, "stenar. Variablerna är koordinater och landskap,",
    "stilgrupp, kors och kortkvistrunor, korsets form enligt Lagers typologi (RAÄ:s Runor 2020), elva språkdrag, fem",
    "formler, de 100 vanligaste runbigrammen och nio",
    "innehållskategorier. Modellen utvärderades med", FOLDS, "-faldig stratifierad korsvalidering upprepad", REPEATS,
    "gånger; sannolikheterna för varje sten kommer från de modeller som inte såg stenen. Samma utvärdering gjordes med",
    "hela socknar respektive härader utelämnade (grupperad korsvalidering), så att stenar från samma plats aldrig",
    "fanns både i tränings- och testdata. Delmodeller med bara geografi,",
    "bara stil respektive bara språk och innehåll visar vad varje slags belägg bidrar med. Förslag ges bara för stenar",
    "inom", NEAR_KM, "km från en träningssten, och sannolikheterna gäller under antagandet att ristaren är en av de",
    length(lv), "ristarna i modellen. Omkalibrerade sannolikheter (p upphöjt till", A_CAL,
    "och omnormerat) finns som p_cal, eftersom skogens egna visade sig för försiktiga när de prövades mot de signerade",
    "stenarna; gränserna i stenöversikten gäller skogens egna."
  ),
  caveat = paste(
    "Rundatas attribueringar i Södermanland, Uppland, Västmanland och Gästrikland bygger till stor del på Axelson (1993),",
    "som själv vägde in stil, stavning och geografi. Modellen lär sig därför delvis att återskapa de bedömningarna, och",
    "korsvalideringen mäter överensstämmelse med dem snarare än med en oberoende sanning."
  )
)
write_result(result, out, "attribution")
