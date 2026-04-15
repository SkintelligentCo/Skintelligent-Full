from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.models.schemas import (
    PersonalizedProductAnalysis,
    PersonalizedProductSummary,
    Product,
    ProductExplanation,
    RecommendationHistoryRecord,
    RecommendationItem,
    RecommendationResponse,
    ScoreBreakdown,
    SkinProfile,
    UserRecord,
)
from app.repositories.catalog import CatalogRepository
from app.repositories.users import UserRepository


class RecommendationService:
    def __init__(self, user_repository: UserRepository, catalog_repository: CatalogRepository) -> None:
        self.user_repository = user_repository
        self.catalog_repository = catalog_repository

    def get_recommendations(
        self,
        user_id: int,
        *,
        limit: int = 5,
        use_cached: bool = True,
        profile: SkinProfile | None = None,
    ) -> RecommendationResponse:
        profile = self._resolve_profile(user_id, profile)
        if use_cached:
            cached = self.user_repository.get_latest_recommendation_batch(user_id)
            if cached:
                product_ids = [record.product_id for record in cached[:limit]]
                products = {
                    product.product_id: product
                    for product in self.catalog_repository.list_products_by_ids(product_ids)
                }
                return RecommendationResponse(
                    user_id=user_id,
                    generated_at=cached[0].date_recommended,
                    recommendations=[
                        RecommendationItem(
                            product_id=record.product_id,
                            product_name=products[record.product_id].product_name,
                            rank=index + 1,
                            final_score=record.recommendation_score,
                            score_breakdown=record.score_breakdown,
                            reason_codes=record.reason_codes,
                            warnings=record.warnings,
                            worth_the_hype={
                                "score": products[record.product_id].worth_the_hype_score,
                                "label": products[record.product_id].worth_the_hype_label,
                            },
                        )
                        for index, record in enumerate(cached[:limit])
                        if record.product_id in products
                    ],
                )
        return self._build_response(user_id=user_id, profile=profile, limit=limit, persist=False)

    def generate_and_persist(
        self,
        user_id: int,
        *,
        limit: int = 5,
        profile: SkinProfile | None = None,
    ) -> RecommendationResponse:
        profile = self._resolve_profile(user_id, profile)
        return self._build_response(user_id=user_id, profile=profile, limit=limit, persist=True)

    def explain_product(
        self,
        user_id: int,
        product_id: int,
        *,
        profile: SkinProfile | None = None,
    ) -> ProductExplanation:
        profile = self._resolve_profile(user_id, profile)
        analysis = self.analyze_product(user_id, product_id, profile=profile)

        return ProductExplanation(
            user_id=user_id,
            product_id=analysis.product.product_id,
            product_name=analysis.product.product_name,
            summary=analysis.summary,
            ingredient_match_explanation=analysis.ingredient_match_explanation,
            sentiment_summary=analysis.sentiment_summary,
            skin_type_insight=analysis.skin_type_insight,
            reason_codes=analysis.reason_codes,
            warnings=analysis.warnings,
            score_breakdown=analysis.score_breakdown,
            worth_the_hype=analysis.worth_the_hype,
        )

    def list_personalized_products(
        self,
        user_id: int,
        *,
        search: str | None = None,
        category: str | None = None,
        skin_type: str | None = None,
        concern: str | None = None,
        limit: int = 12,
        profile: SkinProfile | None = None,
    ) -> list[PersonalizedProductSummary]:
        profile = self._resolve_profile(user_id, profile)
        products = self.catalog_repository.list_products(
            search=search,
            category=category,
            skin_type=skin_type,
            concern=concern,
        )
        recent_product_ids = self.user_repository.get_recent_recommended_product_ids(user_id)
        saved_product_ids = self.user_repository.get_saved_product_ids(user_id)
        scored = [
            self._score_product(
                product,
                profile,
                recent_product_ids=recent_product_ids,
                saved_product_ids=saved_product_ids,
                rank=1,
            )
            for product in products
        ]
        scored.sort(key=lambda item: item.final_score, reverse=True)

        products_by_id = {product.product_id: product for product in products}
        return [
            PersonalizedProductSummary(
                product_id=recommendation.product_id,
                product_name=recommendation.product_name,
                brand=products_by_id[recommendation.product_id].brand,
                category=products_by_id[recommendation.product_id].category,
                price=products_by_id[recommendation.product_id].price,
                description=products_by_id[recommendation.product_id].description,
                ingredients=products_by_id[recommendation.product_id].ingredients,
                final_score=recommendation.final_score,
                reason_codes=recommendation.reason_codes,
                warnings=recommendation.warnings,
                worth_the_hype=recommendation.worth_the_hype,
                saved=recommendation.product_id in saved_product_ids,
            )
            for recommendation in scored[:limit]
            if recommendation.product_id in products_by_id
        ]

    def analyze_product(
        self,
        user_id: int,
        product_id: int,
        *,
        profile: SkinProfile | None = None,
    ) -> PersonalizedProductAnalysis:
        profile = self._resolve_profile(user_id, profile)
        product = self.catalog_repository.get_product(product_id)
        if not product:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

        saved_product_ids = self.user_repository.get_saved_product_ids(user_id)
        recommendation = self._score_product(
            product,
            profile,
            recent_product_ids=self.user_repository.get_recent_recommended_product_ids(user_id),
            saved_product_ids=saved_product_ids,
            rank=1,
        )
        summary, ingredient_summary, sentiment_summary, skin_type_summary = self._build_analysis_copy(
            product,
            profile,
            recommendation,
        )
        return PersonalizedProductAnalysis(
            product=product,
            final_score=recommendation.final_score,
            score_breakdown=recommendation.score_breakdown,
            reason_codes=recommendation.reason_codes,
            warnings=recommendation.warnings,
            worth_the_hype=recommendation.worth_the_hype,
            summary=summary,
            ingredient_match_explanation=ingredient_summary,
            sentiment_summary=sentiment_summary,
            skin_type_insight=skin_type_summary,
            saved=product_id in saved_product_ids,
        )

    def _build_response(
        self,
        *,
        user_id: int,
        profile: SkinProfile,
        limit: int,
        persist: bool,
    ) -> RecommendationResponse:
        products = self.catalog_repository.list_products()
        recent_product_ids = self.user_repository.get_recent_recommended_product_ids(user_id)
        saved_product_ids = self.user_repository.get_saved_product_ids(user_id)
        scored = [
            self._score_product(
                product,
                profile,
                recent_product_ids=recent_product_ids,
                saved_product_ids=saved_product_ids,
                rank=1,
            )
            for product in products
        ]
        scored.sort(key=lambda item: item.final_score, reverse=True)

        ranked = [
            recommendation.model_copy(update={"rank": index + 1})
            for index, recommendation in enumerate(scored[:limit])
        ]

        response = RecommendationResponse(
            user_id=user_id,
            generated_at=datetime.now(timezone.utc),
            recommendations=ranked,
        )

        if persist:
            history_records: list[RecommendationHistoryRecord] = []
            for recommendation in ranked:
                history_records.append(
                    RecommendationHistoryRecord(
                        rec_id=0,
                        user_id=user_id,
                        product_id=recommendation.product_id,
                        recommendation_score=recommendation.final_score,
                        reason_codes=recommendation.reason_codes,
                        warnings=recommendation.warnings,
                        score_breakdown=recommendation.score_breakdown,
                        date_recommended=response.generated_at,
                    )
                )
            self.user_repository.add_recommendation_history(history_records)

        return response

    def _score_product(
        self,
        product: Product,
        profile: SkinProfile,
        *,
        recent_product_ids: set[int],
        saved_product_ids: set[int],
        rank: int,
    ) -> RecommendationItem:
        ingredient_score = self._ingredient_match(product, profile)
        skin_type_score = self._skin_type_match(product, profile)
        review_sentiment = self._review_sentiment(product, profile)
        popularity = product.popularity_score
        worth_the_hype = product.worth_the_hype_score

        final_score = (
            0.30 * ingredient_score
            + 0.25 * skin_type_score
            + 0.20 * review_sentiment
            + 0.15 * popularity
            + 0.10 * worth_the_hype
        )

        if product.product_id in recent_product_ids:
            final_score -= 0.08
        if product.product_id in saved_product_ids:
            final_score -= 0.04

        final_score = round(max(0.0, min(final_score, 1.0)), 4)
        breakdown = ScoreBreakdown(
            ingredient_match=round(ingredient_score, 4),
            skin_type_match=round(skin_type_score, 4),
            review_sentiment=round(review_sentiment, 4),
            popularity=round(popularity, 4),
            worth_the_hype=round(worth_the_hype, 4),
        )

        reason_codes, warnings = self._build_reasons_and_warnings(product, profile, breakdown)
        return RecommendationItem(
            product_id=product.product_id,
            product_name=product.product_name,
            rank=rank,
            final_score=final_score,
            score_breakdown=breakdown,
            reason_codes=reason_codes,
            warnings=warnings,
            worth_the_hype={
                "score": round(product.worth_the_hype_score, 4),
                "label": product.worth_the_hype_label,
            },
        )

    def _ingredient_match(self, product: Product, profile: SkinProfile) -> float:
        preferred = set(profile.ingredient_preferences)
        avoided = set(profile.ingredient_avoid)
        ingredients = set(product.ingredients)
        free_from = set(product.free_from)

        preferred_ratio = len(preferred & ingredients) / len(preferred) if preferred else 0.5
        avoid_hits = len(avoided & ingredients)
        avoid_penalty = avoid_hits / max(len(avoided), 1) if avoided else 0.0
        protected_bonus = 0.1 if avoided and avoided.issubset(free_from | {"fragrance", "alcohol"}) else 0.0

        score = 0.45 + 0.45 * preferred_ratio - 0.35 * avoid_penalty + protected_bonus

        if profile.fragrance_allergy and "fragrance" in ingredients:
            score -= 0.25
        if profile.acne_prone and "comedogenic" in product.tags:
            score -= 0.2
        return max(0.0, min(score, 1.0))

    def _skin_type_match(self, product: Product, profile: SkinProfile) -> float:
        score = 0.2
        if profile.skin_type.value in product.skin_types:
            score += 0.45

        matched_concerns = len(set(profile.skin_concerns).intersection(product.skin_concerns))
        concern_ratio = matched_concerns / max(len(profile.skin_concerns), 1)
        score += 0.2 * concern_ratio

        if product.category in profile.preferred_product_types:
            score += 0.08

        if profile.skin_sensitivity.value in {"high", "very high"}:
            score += 0.07 if product.irritation_risk <= 0.2 else -0.1
        elif product.irritation_risk <= 0.2:
            score += 0.03

        if self._price_matches_budget(product.price, profile.budget_range.value):
            score += 0.05
        return max(0.0, min(score, 1.0))

    def _review_sentiment(self, product: Product, profile: SkinProfile) -> float:
        skin_type_sentiment = product.review_sentiment_by_skin_type.get(profile.skin_type.value, 0.65)
        concern_scores = [
            product.concern_sentiment.get(concern, 0.65) for concern in profile.skin_concerns
        ]
        concern_sentiment = sum(concern_scores) / len(concern_scores) if concern_scores else 0.65
        sensitivity_penalty = (
            0.08
            if profile.skin_sensitivity.value in {"high", "very high"} and product.irritation_risk > 0.4
            else 0.0
        )
        return max(0.0, min((skin_type_sentiment + concern_sentiment) / 2 - sensitivity_penalty, 1.0))

    def _build_reasons_and_warnings(
        self,
        product: Product,
        profile: SkinProfile,
        breakdown: ScoreBreakdown,
    ) -> tuple[list[str], list[str]]:
        reasons: list[str] = []
        warnings: list[str] = []

        matched_concerns = sorted(set(profile.skin_concerns).intersection(product.skin_concerns))
        preferred_ingredients = sorted(set(profile.ingredient_preferences).intersection(product.ingredients))
        blocked_ingredients = sorted(set(profile.ingredient_avoid).intersection(product.ingredients))

        if profile.skin_type.value in product.skin_types:
            reasons.append(f"Matches {profile.skin_type.value} skin")
        if matched_concerns:
            reasons.append(f"Targets {', '.join(matched_concerns)}")
        if preferred_ingredients:
            reasons.append(
                f"Contains preferred ingredient: {', '.join(preferred_ingredients)}"
            )
        if breakdown.review_sentiment >= 0.78:
            reasons.append("Highly rated by users with similar skin types")
        if profile.skin_sensitivity.value in {"high", "very high"} and product.irritation_risk <= 0.2:
            reasons.append("Low irritation risk")
        if self._price_matches_budget(product.price, profile.budget_range.value):
            reasons.append(f"Fits {profile.budget_range.value} budget range")

        if blocked_ingredients:
            warnings.append(f"Contains avoided ingredient(s): {', '.join(blocked_ingredients)}")
        if profile.fragrance_allergy and "fragrance" in product.ingredients:
            warnings.append("Contains fragrance")
        if product.irritation_risk >= 0.55:
            warnings.append("Higher irritation risk than average")
        if not self._price_matches_budget(product.price, profile.budget_range.value):
            warnings.append("Outside the preferred budget range")

        if not reasons:
            reasons.append("Balanced overall fit across ingredients, sentiment, and popularity")
        return reasons[:5], warnings[:4]

    def _build_analysis_copy(
        self,
        product: Product,
        profile: SkinProfile,
        recommendation: RecommendationItem,
    ) -> tuple[str, str, str, str]:
        matched_concerns = sorted(set(profile.skin_concerns).intersection(product.skin_concerns))
        preferred_ingredients = sorted(
            set(profile.ingredient_preferences).intersection(product.ingredients)
        )

        ingredient_summary = (
            "Contains "
            + ", ".join(preferred_ingredients)
            + " from the user's preferred ingredient list."
            if preferred_ingredients
            else "Does not strongly align with the preferred ingredient list, but avoids the main restricted ingredients."
        )
        sentiment_score = recommendation.score_breakdown.review_sentiment
        sentiment_summary = (
            f"Peer-review sentiment is strong at {sentiment_score:.2f} for similar skin profiles."
            if sentiment_score >= 0.75
            else f"Peer-review sentiment is mixed at {sentiment_score:.2f}, so the product should be introduced carefully."
        )
        skin_type_summary = (
            f"Supports {profile.skin_type.value} skin and directly targets {', '.join(matched_concerns)}."
            if matched_concerns
            else f"Supports {profile.skin_type.value} skin, but concern coverage is more general than targeted."
        )
        summary = (
            f"{product.product_name} ranks well because it balances ingredient fit, "
            f"skin-type compatibility, and social proof for this user's profile."
        )
        return summary, ingredient_summary, sentiment_summary, skin_type_summary

    def _price_matches_budget(self, price: float, budget_range: str) -> bool:
        budget_map = {
            "low": (0, 20),
            "mid": (20, 45),
            "high": (45, 70),
            "luxury": (70, 999),
        }
        minimum, maximum = budget_map.get(budget_range, (0, 999))
        return minimum <= price <= maximum

    def _resolve_profile(self, user_id: int, profile: SkinProfile | None) -> SkinProfile:
        if profile is not None:
            return profile
        _, loaded_profile = self._load_user_context(user_id)
        return loaded_profile

    def _load_user_context(self, user_id: int) -> tuple[UserRecord, SkinProfile]:
        user = self.user_repository.get_user(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        profile = self.user_repository.get_profile_by_user_id(user_id)
        if not profile:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User does not have a skin profile yet.",
            )
        return user, profile
