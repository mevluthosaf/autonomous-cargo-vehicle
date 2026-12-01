package com.example.autonomuscargoapp

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import com.example.autonomuscargoapp.data.map.SelcukCampusMapLoader
import com.example.autonomuscargoapp.data.repository.MockGpsRepository
import com.example.autonomuscargoapp.domain.repository.CargoVehicleRepository
import com.example.autonomuscargoapp.ui.admin.AdminViewModel
import com.example.autonomuscargoapp.ui.customer.CustomerViewModel
import com.example.autonomuscargoapp.ui.navigation.AutonomousCargoNavHost
import com.example.autonomuscargoapp.ui.theme.AutonomusCargoAppTheme

class MainActivity : ComponentActivity() {

    // assets/selcuk_bisiklet_yollari.json dosyasını okuyarak gerçek kampüs yollarını yükler
    private val cargoRepository: CargoVehicleRepository by lazy {
        val mapData = SelcukCampusMapLoader.load(applicationContext)
        MockGpsRepository(mapData = mapData)
    }

    private val customerViewModel: CustomerViewModel by lazy {
        ViewModelProvider(
            this,
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return CustomerViewModel(cargoRepository) as T
                }
            }
        )[CustomerViewModel::class.java]
    }

    private val adminViewModel: AdminViewModel by lazy {
        ViewModelProvider(
            this,
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return AdminViewModel(cargoRepository) as T
                }
            }
        )[AdminViewModel::class.java]
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            AutonomusCargoAppTheme {
                AutonomousCargoNavHost(
                    customerViewModel = customerViewModel,
                    adminViewModel = adminViewModel
                )
            }
        }
    }
}
