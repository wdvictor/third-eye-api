from django.db import models 
import base64 
from django.core.exceptions import ValidationError 
from rest_framework import serializers 


class Person(models.Model):
    person_id = models.CharField(
        max_length=50, 
        unique=True, 
        help_text="Unique person ID (e.g., person_1, person_2)"
    )
    name = models.CharField(max_length=100, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.person_id} - {self.name or 'No name'}"
    
    class Meta:
        ordering = ['person_id']  
        verbose_name = "Person" 
        verbose_name_plural = "Persons" 

# 
class DetectionEvent(models.Model):
    """Represents a detection event, such as a **face** or **motion** detection"""

    FACE_STATUS_CHOICES = [
        ('known', 'Known'),
        ('unknown', 'Unknown'),
        ('none', 'No face detected'),
    ]
    
    timestamp = models.DateTimeField(
        help_text="Detection event timestamp"
    )
    image = models.TextField(
        help_text="Base64 encoded image"
    )
    face_detected = models.BooleanField(
        default=False,
        help_text="Whether face was detected"
    )
    face_status = models.CharField(
        max_length=10,
        choices=FACE_STATUS_CHOICES,
        default='none',
        help_text="Face recognition status"
    )
    person = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Identified person (if known)"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    confidence_score = models.FloatField(
        null=True, 
        blank=True,
        help_text="Detection confidence level (0.0 to 1.0)"
    )
    
    def clean(self):
        """Custom validation logic for DetectionEvent fields"""

        super().clean()
        
        if self.image:
            try:
                # If image is a data URL, extract the base64 part
                if self.image.startswith('data:image'):
                    self.image = self.image.split(',')[1]

                # Try to decode the base64 image to ensure it's valid
                base64.b64decode(self.image)

            except Exception:
                raise ValidationError({
                    'image': 'Image must be in valid base64 format'
                })
            
        # Ensure face_status and face_detected are consistent
        if not self.face_detected and self.face_status != 'none':
            raise ValidationError({
                'face_status': 'If no face was detected, face_status must be "none"'
            })
        
        if self.face_detected and self.face_status == 'none':
            raise ValidationError({
                'face_status': 'If face was detected, face_status cannot be "none"'
            })
        
        # If face is known, person must be specified
        if self.face_status == 'known' and not self.person:
            raise ValidationError({
                'person': 'Person must be specified when face_status is "known"'
            })
        
        # If face is not known, person should not be specified
        if self.face_status != 'known' and self.person:
            raise ValidationError({
                'person': 'Person should only be specified when face_status is "known"'
            })
    
    def save(self, *args, **kwargs):
        """Saves the DetectionEvent instance, associating a Person if needed"""

        self.full_clean() 
        
        # If _person_id attribute is set and person is not assigned, try to get or create the Person
        if hasattr(self, '_person_id') and not self.person:
            try:
                self.person = Person.objects.get(person_id=self._person_id)
            except Person.DoesNotExist:
                self.person = Person.objects.create(person_id=self._person_id)
        
        super().save(*args, **kwargs)
    
    @property
    def image_preview(self):
        # Returns a shortened base64 string for image preview (first 50 chars)
        if self.image:
            return f"data:image/jpeg;base64,{self.image[:50]}..."
        return None
    
    def get_image_data(self):
        """Decodes the base64 image and returns the binary data"""
        if self.image:
            try:
                return base64.b64decode(self.image)
            except:
                return None
        return None
    
    def __str__(self):
        person_info = f" - {self.person.person_id}" if self.person else ""
        return f"Detection {self.timestamp.strftime('%m/%d/%Y %H:%M')}{person_info}"
    
    class Meta:
        ordering = ['-timestamp']  
        verbose_name = "Detection Event"
        verbose_name_plural = "Detection Events"
        indexes = [
            models.Index(fields=['timestamp']),  
            models.Index(fields=['face_status']),  
            models.Index(fields=['motion_detected']), 
            models.Index(fields=['face_detected']),  
        ]



# Serializer for the Person model, used for API representation
class PersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Person
        fields = ['person_id', 'name', 'created_at', 'is_active']  # is_active should exist in model
        read_only_fields = ['created_at']

# Serializer for the DetectionEvent model, used for API representation
class DetectionEventSerializer(serializers.ModelSerializer):
    person_id = serializers.CharField(write_only=True, required=False, allow_blank=True)  # Used for input only
    person_details = PersonSerializer(source='person', read_only=True)  # Nested serializer for person details
    
    class Meta:
        model = DetectionEvent
        fields = [
            'id', 'timestamp', 'image', 'motion_detected', 'face_detected',
            'face_status', 'person_id', 'person_details', 'confidence_score',
            'camera_id', 'location', 'created_at'
        ]  # Some fields (motion_detected, camera_id, location) should exist in model
        read_only_fields = ['id', 'created_at', 'person_details']
    
    def create(self, validated_data):
        # Creates a new DetectionEvent instance from validated data
        person_id = validated_data.pop('person_id', None)
        event = DetectionEvent(**validated_data)
        # If person_id is provided and face_status is 'known', associate or create the Person
        if person_id and validated_data.get('face_status') == 'known':
            person, created = Person.objects.get_or_create(
                person_id=person_id,
                defaults={'name': f'Person {person_id}'}
            )
            event.person = person
        event.save()  # Save the DetectionEvent instance
        return event
    
    def validate(self, data):
        # Validates the input data for DetectionEvent
        face_detected = data.get('face_detected', False)
        face_status = data.get('face_status', 'none')
        person_id = data.get('person_id')
        # Ensure face_status and face_detected are consistent
        if not face_detected and face_status != 'none':
            raise serializers.ValidationError(
                "If face_detected is False, face_status must be 'none'"
            )
        # If face_status is 'known', person_id must be provided
        if face_status == 'known' and not person_id:
            raise serializers.ValidationError(
                "person_id is required when face_status is 'known'"
            )
        return data

from rest_framework import viewsets  # DRF viewsets for API endpoints
from rest_framework.decorators import action  # For custom actions in viewsets
from rest_framework.response import Response  # For API responses
from django.utils import timezone  # For timezone-aware datetime
from datetime import timedelta  # For time calculations

# ViewSet for DetectionEvent, provides CRUD and custom actions for API
class DetectionEventViewSet(viewsets.ModelViewSet):
    queryset = DetectionEvent.objects.all()  # Default queryset for all events
    serializer_class = DetectionEventSerializer  # Serializer to use
    
    def get_queryset(self):
        # Returns a filtered queryset based on query parameters from the request
        queryset = DetectionEvent.objects.all()
        face_status = self.request.query_params.get('face_status')
        motion_only = self.request.query_params.get('motion_only')
        camera_id = self.request.query_params.get('camera_id')
        # Filter by face_status if provided
        if face_status:
            queryset = queryset.filter(face_status=face_status)
        # Filter by motion_detected if motion_only is 'true'
        if motion_only == 'true':
            queryset = queryset.filter(motion_detected=True)
        # Filter by camera_id if provided
        if camera_id:
            queryset = queryset.filter(camera_id=camera_id)
        return queryset
    
    @action(detail=False, methods=['get'])
    def recent(self, request):
        # Custom action: returns events from the last 24 hours
        last_24h = timezone.now() - timedelta(hours=24)
        events = self.queryset.filter(timestamp__gte=last_24h)
        serializer = self.get_serializer(events, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def known_faces(self, request):
        # Custom action: returns only events with known faces
        events = self.queryset.filter(face_status='known')
        serializer = self.get_serializer(events, many=True)
        return Response(serializer.data)

# ViewSet for Person, provides CRUD for Person API
class PersonViewSet(viewsets.ModelViewSet):
    queryset = Person.objects.all()  # Default queryset for all persons
    serializer_class = PersonSerializer  # Serializer to use
    lookup_field = 'person_id'  # Use person_id as the lookup field for detail routes

