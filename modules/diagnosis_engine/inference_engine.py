"""
Medical Inference Engine Module

This module provides functionality for diagnostic reasoning based on medical knowledge
and patient data, using various inference methods including rule-based reasoning,
Bayesian networks, case-based reasoning, and deep learning approaches.
"""

import os
import json
import logging
import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Any, Optional, Set, Union
from pathlib import Path
import networkx as nx
from sklearn.metrics.pairwise import cosine_similarity
from collections import defaultdict

from .knowledge_graph import MedicalKnowledgeGraph

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class MedicalInferenceEngine:
    """
    Medical Inference Engine for diagnostic reasoning.
    
    This class provides methods for inferring diagnoses based on patient data,
    using various reasoning methods including rule-based, Bayesian networks,
    case-based reasoning, and deep learning approaches.
    """
    
    def __init__(self, knowledge_graph: Optional[MedicalKnowledgeGraph] = None, config_path: Optional[str] = None):
        """
        Initialize the Medical Inference Engine.
        
        Args:
            knowledge_graph: Medical knowledge graph to use for reasoning.
                            If None, a new knowledge graph will be created.
            config_path: Path to the configuration file for the inference engine.
                         If None, default configuration will be used.
        """
        self.knowledge_graph = knowledge_graph if knowledge_graph else MedicalKnowledgeGraph()
        self.config = self._load_config(config_path)
        self.reasoning_methods = {
            "rule_based": self._rule_based_reasoning,
            "bayesian_network": self._bayesian_network_reasoning,
            "case_based": self._case_based_reasoning,
            "deep_learning": self._deep_learning_reasoning,
            "hybrid": self._hybrid_reasoning
        }
        self.case_database = []  # For case-based reasoning
        self.rules = []  # For rule-based reasoning
        logger.info("Medical Inference Engine initialized")
    
    def _load_config(self, config_path: Optional[str]) -> Dict[str, Any]:
        """
        Load configuration from file or use default configuration.
        
        Args:
            config_path: Path to the configuration file.
            
        Returns:
            Dictionary containing configuration parameters.
        """
        default_config = {
            "reasoning_methods": ["rule_based", "bayesian_network", "case_based", "deep_learning"],
            "default_method": "hybrid",
            "confidence_threshold": 0.65,
            "max_differential_diagnoses": 5
        }
        
        if config_path and os.path.exists(config_path):
            try:
                with open(config_path, 'r') as f:
                    config = json.load(f).get("inference_engine", {})
                    logger.info(f"Loaded configuration from {config_path}")
                    return config
            except Exception as e:
                logger.error(f"Error loading configuration: {e}")
                return default_config
        else:
            # Try to load from the default location
            try:
                base_dir = Path(__file__).parent.parent.parent
                default_path = base_dir / "config" / "diagnosis_engine_config.json"
                if os.path.exists(default_path):
                    with open(default_path, 'r') as f:
                        config = json.load(f).get("inference_engine", {})
                        logger.info(f"Loaded configuration from {default_path}")
                        return config
            except Exception as e:
                logger.error(f"Error loading default configuration: {e}")
            
            logger.info("Using default inference engine configuration")
            return default_config
    
    def load_rules(self, rules_file: str) -> None:
        """
        Load diagnostic rules from a JSON file.
        
        Args:
            rules_file: Path to the JSON file containing diagnostic rules.
        """
        try:
            with open(rules_file, 'r') as f:
                self.rules = json.load(f)
            logger.info(f"Loaded {len(self.rules)} diagnostic rules from {rules_file}")
        except Exception as e:
            logger.error(f"Error loading rules: {e}")
    
    def load_cases(self, cases_file: str) -> None:
        """
        Load previous cases for case-based reasoning.
        
        Args:
            cases_file: Path to the CSV file containing previous cases.
        """
        try:
            self.case_database = pd.read_csv(cases_file).to_dict('records')
            logger.info(f"Loaded {len(self.case_database)} cases from {cases_file}")
        except Exception as e:
            logger.error(f"Error loading cases: {e}")
    
    def diagnose(self, patient_data: Dict[str, Any], method: Optional[str] = None) -> Dict[str, Any]:
        """
        Generate diagnostic suggestions based on patient data.
        
        Args:
            patient_data: Dictionary containing patient data, including:
                         - demographics: age, gender, etc.
                         - symptoms: list of symptoms
                         - medical_history: past medical conditions
                         - lab_results: laboratory test results
                         - image_analysis: results from image analysis
                         - text_analysis: results from clinical text analysis
            method: Reasoning method to use. If None, the default method from
                   configuration will be used.
                   
        Returns:
            Dictionary containing diagnostic results, including:
            - primary_diagnosis: most likely diagnosis
            - differential_diagnoses: alternative diagnoses
            - confidence_scores: confidence scores for each diagnosis
            - evidence: supporting evidence for diagnoses
            - explanation: explanation of the reasoning process
        """
        if method is None:
            method = self.config.get("default_method", "hybrid")
        
        if method not in self.reasoning_methods:
            logger.warning(f"Unknown reasoning method: {method}, using default")
            method = self.config.get("default_method", "hybrid")
        
        # Preprocess patient data
        processed_data = self._preprocess_patient_data(patient_data)
        
        # Apply the selected reasoning method
        reasoning_func = self.reasoning_methods[method]
        diagnosis_results = reasoning_func(processed_data)
        
        # Filter results based on confidence threshold
        confidence_threshold = self.config.get("confidence_threshold", 0.65)
        max_differential = self.config.get("max_differential_diagnoses", 5)
        
        filtered_diagnoses = [d for d in diagnosis_results["diagnoses"] 
                             if d["confidence"] >= confidence_threshold]
        
        # Sort by confidence score and limit to max_differential
        sorted_diagnoses = sorted(filtered_diagnoses, key=lambda x: x["confidence"], reverse=True)
        primary_diagnosis = sorted_diagnoses[0] if sorted_diagnoses else None
        differential_diagnoses = sorted_diagnoses[1:max_differential+1] if len(sorted_diagnoses) > 1 else []
        
        # Generate explanation
        explanation = self._generate_explanation(primary_diagnosis, differential_diagnoses, 
                                               diagnosis_results["evidence"], method)
        
        return {
            "success": True,
            "primary_diagnosis": primary_diagnosis,
            "differential_diagnoses": differential_diagnoses,
            "evidence": diagnosis_results["evidence"],
            "explanation": explanation,
            "method": method,
            "confidence_threshold": confidence_threshold
        }
    
    def _preprocess_patient_data(self, patient_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Preprocess patient data for diagnostic reasoning.
        
        Args:
            patient_data: Raw patient data.
            
        Returns:
            Preprocessed patient data.
        """
        processed_data = patient_data.copy()
        
        # Normalize symptom names
        if "symptoms" in processed_data:
            processed_data["symptoms"] = [self._normalize_term(s) for s in processed_data["symptoms"]]
        
        # Normalize disease names in medical history
        if "medical_history" in processed_data:
            processed_data["medical_history"] = [self._normalize_term(d) for d in processed_data["medical_history"]]
        
        # Extract entities from text analysis if available
        if "text_analysis" in processed_data:
            text_analysis = processed_data["text_analysis"]
            
            # Extract symptoms from text analysis if not already provided
            if "symptoms" not in processed_data and "entities" in text_analysis:
                symptoms = [e["text"] for e in text_analysis["entities"] 
                           if e["label"].lower() == "symptom"]
                processed_data["symptoms"] = symptoms
            
            # Extract medical history from text analysis if not already provided
            if "medical_history" not in processed_data and "entities" in text_analysis:
                diseases = [e["text"] for e in text_analysis["entities"] 
                           if e["label"].lower() == "disease"]
                processed_data["medical_history"] = diseases
        
        return processed_data
    
    def _normalize_term(self, term: str) -> str:
        """
        Normalize medical terms for consistent matching.
        
        Args:
            term: Medical term to normalize.
            
        Returns:
            Normalized term.
        """
        # Simple normalization: lowercase and remove trailing whitespace
        normalized = term.lower().strip()
        
        # TODO: Implement more sophisticated normalization using medical ontologies
        
        return normalized
    
    def _rule_based_reasoning(self, patient_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Apply rule-based reasoning for diagnosis.
        
        Args:
            patient_data: Preprocessed patient data.
            
        Returns:
            Dictionary containing diagnoses and supporting evidence.
        """
        diagnoses = []
        evidence = defaultdict(list)
        
        # Extract patient symptoms
        patient_symptoms = set(patient_data.get("symptoms", []))
        
        # Check each rule
        for rule in self.rules:
            rule_name = rule.get("name", "Unknown Rule")
            disease = rule.get("disease", "")
            required_symptoms = set(rule.get("required_symptoms", []))
            supporting_symptoms = set(rule.get("supporting_symptoms", []))
            exclusion_symptoms = set(rule.get("exclusion_symptoms", []))
            
            # Check if any exclusion symptoms are present
            if patient_symptoms.intersection(exclusion_symptoms):
                continue
            
            # Check if all required symptoms are present
            if not required_symptoms.issubset(patient_symptoms):
                continue
            
            # Calculate confidence based on supporting symptoms
            supporting_count = len(patient_symptoms.intersection(supporting_symptoms))
            total_supporting = len(supporting_symptoms)
            
            if total_supporting > 0:
                support_confidence = supporting_count / total_supporting
            else:
                support_confidence = 1.0 if required_symptoms else 0.0
            
            # Adjust confidence based on required symptoms
            required_confidence = 1.0 if required_symptoms else 0.5
            
            # Final confidence is a weighted combination
            confidence = 0.7 * required_confidence + 0.3 * support_confidence
            
            # Add to diagnoses if confidence is high enough
            if confidence > 0:
                diagnoses.append({
                    "disease": disease,
                    "confidence": confidence,
                    "rule": rule_name
                })
                
                # Record evidence
                for symptom in required_symptoms:
                    if symptom in patient_symptoms:
                        evidence[disease].append({
                            "type": "required_symptom",
                            "item": symptom,
                            "weight": "high"
                        })
                
                for symptom in supporting_symptoms:
                    if symptom in patient_symptoms:
                        evidence[disease].append({
                            "type": "supporting_symptom",
                            "item": symptom,
                            "weight": "medium"
                        })
        
        return {
            "diagnoses": diagnoses,
            "evidence": dict(evidence)
        }
    
    def _bayesian_network_reasoning(self, patient_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Apply Bayesian network reasoning for diagnosis.
        
        Args:
            patient_data: Preprocessed patient data.
            
        Returns:
            Dictionary containing diagnoses and supporting evidence.
        """
        diagnoses = []
        evidence = defaultdict(list)
        
        # Extract patient symptoms and other findings
        patient_symptoms = set(patient_data.get("symptoms", []))
        patient_findings = {
            **{f"symptom_{s}": 1 for s in patient_symptoms},
            **{f"lab_{k}": v for k, v in patient_data.get("lab_results", {}).items()}
        }
        
        # Get all disease nodes from the knowledge graph
        disease_nodes = [n for n, data in self.knowledge_graph.graph.nodes(data=True) 
                        if data.get("type") == "disease"]
        
        for disease_id in disease_nodes:
            # Get related symptoms for this disease
            related_nodes = self.knowledge_graph.query_related_nodes(
                disease_id, relation_type="has_symptom", direction="outgoing"
            )
            
            disease_symptoms = [node["id"] for node in related_nodes]
            
            # Skip if no symptoms are defined for this disease
            if not disease_symptoms:
                continue
            
            # Calculate prior probability (can be refined based on prevalence data)
            prior_prob = 0.01  # Default prior probability
            
            # Calculate likelihood using naive Bayes approach
            likelihood = 1.0
            symptom_evidence = []
            
            for symptom in disease_symptoms:
                # Get the conditional probability of the symptom given the disease
                # This should come from the knowledge graph or a probability table
                # For now, we'll use a simplified approach
                edge_data = self.knowledge_graph.graph.get_edge_data(disease_id, symptom) or {}
                conditional_prob = edge_data.get("probability", 0.7)  # Default conditional probability
                
                if symptom in patient_symptoms:
                    likelihood *= conditional_prob
                    symptom_evidence.append({
                        "type": "symptom",
                        "item": symptom,
                        "weight": "high" if conditional_prob > 0.8 else "medium",
                        "probability": conditional_prob
                    })
                else:
                    likelihood *= (1 - conditional_prob)
            
            # Calculate posterior probability using Bayes' rule
            # P(disease|symptoms) = P(symptoms|disease) * P(disease) / P(symptoms)
            # Since P(symptoms) is the same for all diseases, we can ignore it for ranking
            posterior_prob = likelihood * prior_prob
            
            # Add to diagnoses if probability is above zero
            if posterior_prob > 0:
                disease_data = self.knowledge_graph.graph.nodes[disease_id]
                diagnoses.append({
                    "disease": disease_data.get("name", disease_id),
                    "confidence": posterior_prob,
                    "method": "bayesian"
                })
                
                # Record evidence
                evidence[disease_data.get("name", disease_id)] = symptom_evidence
        
        # Normalize confidence scores to [0, 1] range
        max_confidence = max([d["confidence"] for d in diagnoses]) if diagnoses else 1
        for diagnosis in diagnoses:
            diagnosis["confidence"] = diagnosis["confidence"] / max_confidence
        
        return {
            "diagnoses": diagnoses,
            "evidence": dict(evidence)
        }
    
    def _case_based_reasoning(self, patient_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Apply case-based reasoning for diagnosis.
        
        Args:
            patient_data: Preprocessed patient data.
            
        Returns:
            Dictionary containing diagnoses and supporting evidence.
        """
        diagnoses = []
        evidence = defaultdict(list)
        
        # Skip if no case database is available
        if not self.case_database:
            logger.warning("No case database available for case-based reasoning")
            return {"diagnoses": [], "evidence": {}}
        
        # Extract patient features
        patient_features = self._extract_case_features(patient_data)
        
        # Find similar cases
        similar_cases = []
        for case in self.case_database:
            case_features = {k: v for k, v in case.items() if k != "diagnosis"}
            similarity = self._calculate_case_similarity(patient_features, case_features)
            similar_cases.append({
                "case": case,
                "similarity": similarity
            })
        
        # Sort by similarity
        similar_cases.sort(key=lambda x: x["similarity"], reverse=True)
        
        # Get top similar cases
        top_cases = similar_cases[:10]  # Consider top 10 most similar cases
        
        # Count diagnoses in top cases
        diagnosis_counts = defaultdict(int)
        diagnosis_similarities = defaultdict(list)
        
        for case_data in top_cases:
            case = case_data["case"]
            similarity = case_data["similarity"]
            
            diagnosis = case.get("diagnosis", "")
            if diagnosis:
                diagnosis_counts[diagnosis] += 1
                diagnosis_similarities[diagnosis].append(similarity)
        
        # Calculate confidence for each diagnosis
        for diagnosis, count in diagnosis_counts.items():
            # Confidence is based on frequency and average similarity
            frequency = count / len(top_cases)
            avg_similarity = sum(diagnosis_similarities[diagnosis]) / len(diagnosis_similarities[diagnosis])
            confidence = 0.7 * frequency + 0.3 * avg_similarity
            
            diagnoses.append({
                "disease": diagnosis,
                "confidence": confidence,
                "method": "case_based",
                "similar_cases": count
            })
            
            # Record evidence from similar cases
            for i, case_data in enumerate(top_cases):
                case = case_data["case"]
                if case.get("diagnosis") == diagnosis:
                    evidence[diagnosis].append({
                        "type": "similar_case",
                        "item": f"Case {i+1}",
                        "similarity": case_data["similarity"],
                        "weight": "high" if case_data["similarity"] > 0.8 else "medium"
                    })
        
        return {
            "diagnoses": diagnoses,
            "evidence": dict(evidence)
        }
    
    def _extract_case_features(self, patient_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract features from patient data for case-based reasoning.
        
        Args:
            patient_data: Preprocessed patient data.
            
        Returns:
            Dictionary of features for case comparison.
        """
        features = {}
        
        # Extract demographic features
        demographics = patient_data.get("demographics", {})
        features["age"] = demographics.get("age", 0)
        features["gender"] = demographics.get("gender", "unknown")
        
        # Extract symptom features (as binary indicators)
        for symptom in patient_data.get("symptoms", []):
            features[f"symptom_{symptom}"] = 1
        
        # Extract lab result features
        for lab_test, value in patient_data.get("lab_results", {}).items():
            features[f"lab_{lab_test}"] = value
        
        return features
    
    def _calculate_case_similarity(self, features1: Dict[str, Any], features2: Dict[str, Any]) -> float:
        """
        Calculate similarity between two cases based on their features.
        
        Args:
            features1: Features of the first case.
            features2: Features of the second case.
            
        Returns:
            Similarity score between 0 and 1.
        """
        # Combine all feature keys
        all_keys = set(features1.keys()) | set(features2.keys())
        
        # Initialize similarity components
        matches = 0
        total = 0
        
        for key in all_keys:
            # Skip if key is not relevant for comparison
            if key in ["patient_id", "case_id"]:
                continue
            
            total += 1
            
            # Check if both cases have this feature
            if key in features1 and key in features2:
                value1 = features1[key]
                value2 = features2[key]
                
                # Calculate similarity based on feature type
                if isinstance(value1, (int, float)) and isinstance(value2, (int, float)):
                    # Numeric feature: calculate normalized difference
                    max_val = max(abs(value1), abs(value2))
                    if max_val > 0:
                        similarity = 1 - abs(value1 - value2) / max_val
                    else:
                        similarity = 1.0
                elif isinstance(value1, str) and isinstance(value2, str):
                    # String feature: exact match
                    similarity = 1.0 if value1 == value2 else 0.0
                else:
                    # Other types: exact match
                    similarity = 1.0 if value1 == value2 else 0.0
                
                matches += similarity
        
        # Calculate overall similarity
        if total > 0:
            return matches / total
        else:
            return 0.0
    
    def _deep_learning_reasoning(self, patient_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Apply deep learning reasoning for diagnosis.
        
        Args:
            patient_data: Preprocessed patient data.
            
        Returns:
            Dictionary containing diagnoses and supporting evidence.
        """
        # This is a placeholder for deep learning-based diagnosis
        # In a real implementation, this would use a trained neural network model
        
        logger.warning("Deep learning reasoning is not fully implemented")
        
        # Return empty results for now
        return {
            "diagnoses": [],
            "evidence": {}
        }
    
    def _hybrid_reasoning(self, patient_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Apply hybrid reasoning combining multiple methods.
        
        Args:
            patient_data: Preprocessed patient data.
            
        Returns:
            Dictionary containing diagnoses and supporting evidence.
        """
        all_diagnoses = []
        all_evidence = defaultdict(list)
        
        # Apply each enabled reasoning method
        enabled_methods = self.config.get("reasoning_methods", ["rule_based", "bayesian_network"])
        
        for method_name in enabled_methods:
            if method_name == "hybrid":
                continue  # Skip to avoid recursion
                
            if method_name in self.reasoning_methods:
                method_func = self.reasoning_methods[method_name]
                result = method_func(patient_data)
                
                # Add method identifier to each diagnosis
                for diagnosis in result["diagnoses"]:
                    diagnosis["method"] = method_name
                
                all_diagnoses.extend(result["diagnoses"])
                
                # Merge evidence
                for disease, evidence_list in result["evidence"].items():
                    all_evidence[disease].extend(evidence_list)
        
        # Combine diagnoses from different methods
        combined_diagnoses = self._combine_diagnoses(all_diagnoses)
        
        return {
            "diagnoses": combined_diagnoses,
            "evidence": dict(all_evidence)
        }
    
    def _combine_diagnoses(self, diagnoses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Combine diagnoses from different reasoning methods.
        
        Args:
            diagnoses: List of diagnoses from different methods.
            
        Returns:
            Combined list of diagnoses with updated confidence scores.
        """
        # Group diagnoses by disease
        disease_groups = defaultdict(list)
        for diagnosis in diagnoses:
            disease = diagnosis["disease"]
            disease_groups[disease].append(diagnosis)
        
        # Combine diagnoses for each disease
        combined_diagnoses = []
        for disease, group in disease_groups.items():
            # Calculate combined confidence
            # Strategy: weighted average of confidence scores
            method_weights = {
                "rule_based": 0.3,
                "bayesian_network": 0.4,
                "case_based": 0.2,
                "deep_learning": 0.1
            }
            
            total_weight = 0
            weighted_confidence = 0
            
            for diagnosis in group:
                method = diagnosis.get("method", "unknown")
                weight = method_weights.get(method, 0.1)
                confidence = diagnosis.get("confidence", 0)
                
                weighted_confidence += weight * confidence
                total_weight += weight
            
            if total_weight > 0:
                combined_confidence = weighted_confidence / total_weight
            else:
                combined_confidence = 0
            
            # Create combined diagnosis
            combined_diagnosis = {
                "disease": disease,
                "confidence": combined_confidence,
                "methods": [d.get("method", "unknown") for d in group],
                "individual_confidences": {d.get("method", f"method_{i}"): d.get("confidence", 0) 
                                          for i, d in enumerate(group)}
            }
            
            combined_diagnoses.append(combined_diagnosis)
        
        return combined_diagnoses
    
    def _generate_explanation(self, primary_diagnosis: Optional[Dict[str, Any]],
                             differential_diagnoses: List[Dict[str, Any]],
                             evidence: Dict[str, List[Dict[str, Any]]],
                             method: str) -> Dict[str, Any]:
        """
        Generate an explanation for the diagnostic results.
        
        Args:
            primary_diagnosis: Primary diagnosis.
            differential_diagnoses: List of differential diagnoses.
            evidence: Supporting evidence for diagnoses.
            method: Reasoning method used.
            
        Returns:
            Dictionary containing explanation components.
        """
        explanation = {
            "reasoning_method": method,
            "summary": "",
            "primary_diagnosis_explanation": "",
            "differential_diagnoses_explanation": [],
            "evidence_summary": {}
        }
        
        # Generate summary
        if primary_diagnosis:
            disease = primary_diagnosis["disease"]
            confidence = primary_diagnosis["confidence"]
            confidence_text = self._confidence_to_text(confidence)
            
            explanation["summary"] = (
                f"The most likely diagnosis is {disease} ({confidence_text} confidence: {confidence:.2f}). "
                f"This diagnosis was determined using {method} reasoning."
            )
            
            # Generate primary diagnosis explanation
            disease_evidence = evidence.get(disease, [])
            if disease_evidence:
                evidence_text = self._summarize_evidence(disease_evidence)
                explanation["primary_diagnosis_explanation"] = (
                    f"The diagnosis of {disease} is supported by the following evidence: {evidence_text}"
                )
        else:
            explanation["summary"] = "No confident diagnosis could be determined based on the available information."
        
        # Generate differential diagnoses explanation
        for diagnosis in differential_diagnoses:
            disease = diagnosis["disease"]
            confidence = diagnosis["confidence"]
            confidence_text = self._confidence_to_text(confidence)
            
            disease_evidence = evidence.get(disease, [])
            evidence_text = self._summarize_evidence(disease_evidence)
            
            diff_explanation = {
                "disease": disease,
                "confidence": confidence,
                "confidence_text": confidence_text,
                "explanation": f"Alternative diagnosis: {disease} ({confidence_text} confidence: {confidence:.2f}). "
                              f"Supporting evidence: {evidence_text}"
            }
            
            explanation["differential_diagnoses_explanation"].append(diff_explanation)
        
        # Generate evidence summary
        for disease, disease_evidence in evidence.items():
            explanation["evidence_summary"][disease] = self._categorize_evidence(disease_evidence)
        
        return explanation
    
    def _confidence_to_text(self, confidence: float) -> str:
        """
        Convert confidence score to text description.
        
        Args:
            confidence: Confidence score between 0 and 1.
            
        Returns:
            Text description of confidence.
        """
        if confidence >= 0.9:
            return "very high"
        elif confidence >= 0.75:
            return "high"
        elif confidence >= 0.6:
            return "moderate"
        elif confidence >= 0.4:
            return "low"
        else:
            return "very low"
    
    def _summarize_evidence(self, evidence_list: List[Dict[str, Any]]) -> str:
        """
        Summarize evidence items into a text description.
        
        Args:
            evidence_list: List of evidence items.
            
        Returns:
            Text summary of evidence.
        """
        if not evidence_list:
            return "No specific evidence available."
        
        # Group evidence by type and weight
        high_evidence = [e["item"] for e in evidence_list if e.get("weight") == "high"]
        medium_evidence = [e["item"] for e in evidence_list if e.get("weight") == "medium"]
        other_evidence = [e["item"] for e in evidence_list if e.get("weight") not in ["high", "medium"]]
        
        evidence_parts = []
        
        if high_evidence:
            evidence_parts.append(f"Strong indicators: {', '.join(high_evidence)}")
        
        if medium_evidence:
            evidence_parts.append(f"Supporting factors: {', '.join(medium_evidence)}")
        
        if other_evidence:
            evidence_parts.append(f"Other factors: {', '.join(other_evidence)}")
        
        return ". ".join(evidence_parts)
    
    def _categorize_evidence(self, evidence_list: List[Dict[str, Any]]) -> Dict[str, List[str]]:
        """
        Categorize evidence items by type and weight.
        
        Args:
            evidence_list: List of evidence items.
            
        Returns:
            Dictionary with categorized evidence.
        """
        categorized = {
            "symptoms": [],
            "lab_results": [],
            "imaging": [],
            "patient_history": [],
            "other": []
        }
        
        for evidence in evidence_list:
            item = evidence["item"]
            evidence_type = evidence.get("type", "")
            
            if "symptom" in evidence_type:
                categorized["symptoms"].append(item)
            elif "lab" in evidence_type:
                categorized["lab_results"].append(item)
            elif "image" in evidence_type:
                categorized["imaging"].append(item)
            elif "history" in evidence_type:
                categorized["patient_history"].append(item)
            else:
                categorized["other"].append(item)
        
        return categorized
