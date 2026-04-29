"""
Mock data service for development mode.
Provides sample agents when database is unavailable.
"""
from typing import List, Optional
import uuid
from datetime import datetime


class MockAgentData:
    """Mock agent data for development/demo purposes"""
    
    @staticmethod
    def get_sample_agents(search: Optional[str] = None, category: Optional[str] = None) -> List[dict]:
        """Generate sample agent data matching AgentResponse schema"""
        agents = []
        
        # Apply filters
        if search:
            search_lower = search.lower()
            agents = [a for a in agents if search_lower in a["name"].lower() or search_lower in a["description"].lower()]
        
        if category:
            agents = [a for a in agents if a["category"] == category]
        
        return agents

